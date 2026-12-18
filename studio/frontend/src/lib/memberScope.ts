/* 子权限与成员视角订阅：读取服务端 /api/me 返回的生效子权限表。
 * 开发模式开关或管理员权限管控发生变更时广播重取；越权接口始终由服务端校验拒绝。 */
import { useEffect, useState } from "react";
import {
  fetchMe,
  onDevModeChanged,
  onPermissionsChanged,
  type MeResponse,
  type PermissionKey,
  type PermissionMap,
} from "@/lib/api";

export interface PermissionState {
  ready: boolean;
  restricted: boolean;
  isAdmin: boolean;
  devMode: boolean;
  perms: PermissionMap;
}

const INITIAL_STATE: PermissionState = {
  ready: false,
  restricted: false,
  isAdmin: false,
  devMode: false,
  perms: {},
};

function fromMe(m: MeResponse): PermissionState {
  return {
    ready: true,
    restricted: m.restricted === true,
    isAdmin: m.is_admin === true,
    devMode: m.dev_mode === true,
    perms: m.permissions || {},
  };
}

/** 判定某项子权限是否放行：未就绪或服务端未下发时回落到 fallback（兼容旧接口与弱网）。 */
export function hasSubPerm(state: PermissionState, key: PermissionKey, fallback = true): boolean {
  const val = state.perms[key];
  if (typeof val === "boolean") return val;
  return fallback;
}

export function usePermissions(): PermissionState {
  const [state, setState] = useState<PermissionState>(INITIAL_STATE);
  useEffect(() => {
    let alive = true;
    const load = (force = false) => {
      fetchMe(force)
        .then((m) => { if (alive) setState(fromMe(m)); })
        .catch(() => { if (alive) setState((cur) => ({ ...cur, ready: true })); });
    };
    load(false);
    const offDev = onDevModeChanged(() => load(true));
    const offPerm = onPermissionsChanged(() => load(true));
    return () => { alive = false; offDev(); offPerm(); };
  }, []);
  return state;
}

export function useSubPermission(key: PermissionKey, fallback = true): boolean {
  const state = usePermissions();
  return hasSubPerm(state, key, fallback);
}

export function useRestrictedMember(): boolean {
  return usePermissions().restricted;
}
