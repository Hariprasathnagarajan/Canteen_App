import { describe, expect, it } from 'vitest';
import { resolveApiBaseUrl, resolveWsUrl } from './apiConfig';

describe('resolveApiBaseUrl', () => {
  it('uses the Vite proxy during local development', () => {
    expect(resolveApiBaseUrl({ hostname: 'localhost' })).toBe('/api');
  });

  it('uses the production backend by default outside local development', () => {
    expect(resolveApiBaseUrl({ hostname: 'vcafe.netlify.app' })).toBe(
      'https://canteen-app-l261.onrender.com/api'
    );
    expect(resolveApiBaseUrl({ hostname: 'canteen.example.com' })).toBe(
      'https://canteen-app-l261.onrender.com/api'
    );
  });

  it('keeps an explicitly configured absolute backend URL and adds the API path', () => {
    expect(resolveApiBaseUrl({
      hostname: 'localhost',
      configuredUrl: 'https://backend.example.com/',
    })).toBe('https://backend.example.com/api');
  });

  it('does not send a relative Netlify URL to the Netlify frontend host', () => {
    expect(resolveApiBaseUrl({
      hostname: 'vcafe.netlify.app',
      configuredUrl: '/api',
    })).toBe('https://canteen-app-l261.onrender.com/api');
  });
});

describe('resolveWsUrl', () => {
  it('uses custom configured WS URL when provided', () => {
    expect(resolveWsUrl({ configuredUrl: 'wss://custom.ws/live/' })).toBe('wss://custom.ws/live/');
  });

  it('resolves production WSS URL for external hosts', () => {
    expect(resolveWsUrl({ hostname: 'vcafe.netlify.app' })).toBe(
      'wss://canteen-app-l261.onrender.com/ws/live/'
    );
  });

  it('derives WSS URL when an absolute HTTPS API URL is configured', () => {
    expect(resolveWsUrl({
      hostname: 'localhost',
      apiUrl: 'https://canteen-app-l261.onrender.com/api',
    })).toBe('wss://canteen-app-l261.onrender.com/ws/live/');
  });

  it('derives WS URL when an absolute HTTP API URL is configured', () => {
    expect(resolveWsUrl({
      hostname: 'localhost',
      apiUrl: 'http://192.168.1.100:8000/api',
    })).toBe('ws://192.168.1.100:8000/ws/live/');
  });
});
