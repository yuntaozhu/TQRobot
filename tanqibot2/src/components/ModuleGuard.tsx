"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useRobot } from "@/components/RobotProvider";

export function ModuleGuard({ children }: { children: React.ReactNode }) {
  const { modulesOpen, lockReason } = useRobot();
  const router = useRouter();

  useEffect(() => {
    if (!modulesOpen) router.replace("/");
  }, [modulesOpen, router]);

  if (!modulesOpen) {
    return (
      <div className="mx-auto max-w-lg p-8 text-center">
        <p className="text-lg font-semibold text-red-700">未站稳，已返回控制页</p>
        <p className="mt-2 text-sm text-stone-600">{lockReason}</p>
      </div>
    );
  }
  return <>{children}</>;
}
