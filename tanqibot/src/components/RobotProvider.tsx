"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { bumiCmd, bumiState, sleep, type BumiActionId, type BumiState } from "@/lib/bumi";
import { canEnterModules, inferPose, standBlockReason, type Pose } from "@/lib/pose";

type RobotContextValue = {
  serverUp: boolean;
  connecting: boolean;
  connectError: string;
  state: BumiState | null;
  pose: Pose;
  standingHoldMs: number;
  modulesOpen: boolean;
  lockReason: string;
  busy: string;
  lastMsg: string;
  connectLogs: string[];
  connect: (opts?: { restart?: boolean }) => Promise<void>;
  send: (
    action: BumiActionId,
    extra?: { ver?: number; hor?: number; index?: number }
  ) => Promise<void>;
  standUp: () => Promise<void>;
  emergencyStop: () => Promise<void>;
};

const RobotContext = createContext<RobotContextValue | null>(null);

export function useRobot() {
  const ctx = useContext(RobotContext);
  if (!ctx) throw new Error("useRobot must be used within RobotProvider");
  return ctx;
}

export function RobotProvider({ children }: { children: ReactNode }) {
  const [serverUp, setServerUp] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [connectError, setConnectError] = useState("");
  const [state, setState] = useState<BumiState | null>(null);
  const [standingHoldMs, setStandingHoldMs] = useState(0);
  const [busy, setBusy] = useState("");
  const [lastMsg, setLastMsg] = useState("");
  const [connectLogs, setConnectLogs] = useState<string[]>([]);
  const poseHold = useRef<{ pose: Pose; since: number }>({ pose: "unknown", since: Date.now() });

  const pose = inferPose(state?.accel);
  const connected = Boolean(state?.connected || ((state?.mode ?? -1) >= 0 && (state?.frames ?? 0) > 0));
  const mode = state?.mode ?? -1;

  const modulesOpen = canEnterModules({
    serverUp,
    connected,
    mode,
    pose,
    standingHoldMs,
  });
  const lockReason = modulesOpen
    ? ""
    : standBlockReason({ serverUp, connected, mode, pose, standingHoldMs });

  useEffect(() => {
    const now = Date.now();
    if (poseHold.current.pose !== pose) {
      poseHold.current = { pose, since: now };
      setStandingHoldMs(0);
      return;
    }
    if (pose === "standing") setStandingHoldMs(now - poseHold.current.since);
  }, [pose, state?.frames]);

  const poll = useCallback(async () => {
    try {
      const s = await bumiState();
      setState(s);
      setServerUp(true);
    } catch {
      setServerUp(false);
      setState(null);
    }
  }, []);

  useEffect(() => {
    void poll();
    const id = window.setInterval(() => void poll(), 500);
    return () => window.clearInterval(id);
  }, [poll]);

  const connect = useCallback(async (opts?: { restart?: boolean }) => {
    setConnecting(true);
    setConnectError("");
    setConnectLogs([]);
    try {
      if (window.tanqi?.connectBumi) {
        const r = await window.tanqi.connectBumi({ restart: Boolean(opts?.restart) });
        if (r.state) setState(r.state as BumiState);
        if (r.logs?.length) setConnectLogs(r.logs);
        if (!r.ok) {
          setConnectError(r.error || "连接失败");
          setServerUp(Boolean(r.state));
          return;
        }
        const packHint = r.pack ? ` · 轴 ${r.pack}` : "";
        setLastMsg(
          (opts?.restart
            ? "已按新轴模式重启 BumiServer"
            : r.reused
              ? "已连上正在运行的小布米"
              : "BumiServer 已启动，机器人在线") + packHint
        );
      } else {
        try {
          const s = await bumiState();
          setState(s);
          setServerUp(true);
          const online = Boolean(s.connected || ((s.mode ?? -1) >= 0 && (s.frames ?? 0) > 0));
          if (!online) {
            setConnectError("BumiServer 在跑，但没收到机器人状态。请连 VONETS，并关掉多余 BumiServer。");
            return;
          }
          setLastMsg("已连上本机 BumiServer（浏览器模式）");
        } catch {
          setConnectError("未检测到 BumiServer。请先开 BumiServer.exe，或用 npm run electron:dev 由 tanqiBot 拉起。");
          return;
        }
      }
      await poll();
    } finally {
      setConnecting(false);
    }
  }, [poll]);

  const send = useCallback(
    async (action: BumiActionId, extra?: { ver?: number; hor?: number; index?: number }) => {
      const r = await bumiCmd(action, extra);
      const idx =
        extra?.index !== undefined ? ` #${extra.index}` : "";
      setLastMsg(r.msg || r.error || `${action}${idx}${r.skipped ? "（已跳过）" : ""}`);
      await poll();
    },
    [poll]
  );

  const emergencyStop = useCallback(async () => {
    setBusy("停止");
    try {
      await send("default", { ver: 0, hor: 0 });
      setLastMsg("已发送停止");
    } catch (e) {
      setLastMsg(e instanceof Error ? e.message : "停止失败");
    } finally {
      setBusy("");
    }
  }, [send]);

  const standUp = useCallback(async () => {
    setBusy("起身");
    setLastMsg("");
    try {
      let s = await bumiState();
      let m = s.mode ?? -1;

      if (m === 26) {
        setLastMsg("保护模式中，请先处理摔倒，不要起身");
        return;
      }
      if (m === 27) {
        setLastMsg("已经在起身，请等待站稳");
        return;
      }

      if (m === 30) {
        setLastMsg("正在使能…");
        await send("start", { ver: 0, hor: 0 });
        for (let i = 0; i < 40; i++) {
          await sleep(100);
          s = await bumiState();
          m = s.mode ?? -1;
          if (m === 0 || m === 1) break;
        }
      }

      if (m === 0) {
        setLastMsg("进入准备模式…");
        await send("switch", { ver: 0, hor: 0 });
        for (let i = 0; i < 40; i++) {
          await sleep(100);
          s = await bumiState();
          m = s.mode ?? -1;
          if (m === 1) break;
        }
      }

      s = await bumiState();
      m = s.mode ?? -1;
      if (m !== 1) {
        setLastMsg(`无法进入准备模式（当前 Mode ${m}），已中止起身`);
        return;
      }

      setLastMsg("发送起身指令（只发一次）…");
      await send("falltostand", { ver: 0, hor: 0 });

      const t0 = Date.now();
      let saw27 = false;
      while (Date.now() - t0 < 30000) {
        await sleep(200);
        s = await bumiState();
        m = s.mode ?? -1;
        const p = inferPose(s.accel);
        if (m === 26) {
          setLastMsg("进入保护模式，起身失败。请检查周围并确认机器人姿态。");
          await send("default", { ver: 0, hor: 0 });
          return;
        }
        if (m === 27) saw27 = true;
        if (p === "standing" && (m === 1 || m === 0 || m === 8) && (saw27 || Date.now() - t0 > 4000)) {
          setLastMsg("已站稳。可以进入舞台剧或课程。");
          await poll();
          return;
        }
      }
      setLastMsg("起身超时。请目视确认是否站直，未站直不要进后续模块。");
    } catch (e) {
      setLastMsg(e instanceof Error ? e.message : "起身失败");
    } finally {
      setBusy("");
      await poll();
    }
  }, [poll, send]);

  const value = useMemo<RobotContextValue>(
    () => ({
      serverUp,
      connecting,
      connectError,
      state,
      pose,
      standingHoldMs,
      modulesOpen,
      lockReason,
      busy,
      lastMsg,
      connectLogs,
      connect,
      send,
      standUp,
      emergencyStop,
    }),
    [
      serverUp,
      connecting,
      connectError,
      state,
      pose,
      standingHoldMs,
      modulesOpen,
      lockReason,
      busy,
      lastMsg,
      connectLogs,
      connect,
      send,
      standUp,
      emergencyStop,
    ]
  );

  return <RobotContext.Provider value={value}>{children}</RobotContext.Provider>;
}
