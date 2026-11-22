const PRODUCTION_API_URL = 'https://canteen-app-l261.onrender.com/api';
const PRODUCTION_WS_URL = 'wss://canteen-app-l261.onrender.com/ws/live/';
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '0.0.0.0']);

export const resolveApiBaseUrl = ({ hostname = '', configuredUrl = '' } = {}) => {
  let url = configuredUrl || (
    LOCAL_HOSTS.has(hostname) ? '/api' : PRODUCTION_API_URL
  );

  if (hostname.includes('netlify.app') && (!configuredUrl || !configuredUrl.startsWith('http'))) {
    url = PRODUCTION_API_URL;
  }

  url = url.trim().replace(/\/+$/, '');
  if (url.startsWith('http') && !url.endsWith('/api')) {
    url = `${url}/api`;
  }

  return url;
};

export const resolveWsUrl = ({ hostname = '', configuredUrl = '', apiUrl = '' } = {}) => {
  if (configuredUrl) return configuredUrl;

  // If an absolute API URL is configured (e.g., https://... or http://192.168.x.x:8000), derive the WS URL from it
  if (apiUrl && apiUrl.startsWith('http')) {
    const isHttps = apiUrl.startsWith('https:');
    const wsProto = isHttps ? 'wss:' : 'ws:';
    const hostAndPath = apiUrl.replace(/^https?:\/\//, '').replace(/\/api\/?$/, '').replace(/\/+$/, '');
    return `${wsProto}//${hostAndPath}/ws/live/`;
  }

  const isLocal = LOCAL_HOSTS.has(hostname) || hostname === '';
  if (isLocal) {
    if (typeof window !== 'undefined' && window.location && window.location.host) {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      return `${proto}//${window.location.host}/ws/live/`;
    }
    return 'ws://127.0.0.1:8000/ws/live/';
  }

  return PRODUCTION_WS_URL;
};
