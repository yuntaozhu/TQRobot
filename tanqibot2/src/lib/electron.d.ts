export type TanqiApi = {
  connectBumi: () => Promise<{
    ok: boolean;
    reused?: boolean;
    error?: string;
    logs?: string[];
    state?: BumiStateLike;
  }>;
  bumiFetch: (payload: {
    method?: string;
    path: string;
    body?: unknown;
    timeoutMs?: number;
  }) => Promise<{ ok: boolean; status?: number; data?: any; error?: string }>;
  procLogs: () => Promise<string[]>;
};

type BumiStateLike = {
  ok?: boolean;
  connected?: boolean;
  mode?: number;
  frames?: number;
};

declare global {
  interface Window {
    tanqi?: TanqiApi;
  }
}

export {};
