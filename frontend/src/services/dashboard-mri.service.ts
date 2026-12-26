import type { MRIDashboardStats } from 'types/dashboard';
import { EMPTY_DASHBOARD } from 'types/dashboard';

const API_URL = '/api/tricomponent/api/v1/dashboard/stats';
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes

let _cache: MRIDashboardStats | null = null;
let _cacheTime = 0;

export const DashboardMRIService = {
  async fetchStats(): Promise<MRIDashboardStats> {
    const now = Date.now();
    if (_cache && now - _cacheTime < CACHE_TTL_MS) {
      return _cache;
    }
    try {
      const res = await fetch(API_URL);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: MRIDashboardStats = await res.json();
      _cache = data;
      _cacheTime = now;
      return data;
    } catch (err) {
      console.error('[DashboardMRIService] Error:', err);
      return _cache ?? EMPTY_DASHBOARD;
    }
  },
  invalidateCache() {
    _cache = null;
    _cacheTime = 0;
  },
};
