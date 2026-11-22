import { api } from './api';

export async function downloadAuthenticatedExport(endpoint, params = {}, defaultFilename = 'export.csv') {
  const response = await api.get(endpoint, {
    params,
    responseType: 'blob',
  });
  const contentDisposition = response.headers['content-disposition'] || '';
  const encodedName = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i);
  const regularName = contentDisposition.match(/filename="?([^";]+)"?/i);
  const filename = encodedName
    ? decodeURIComponent(encodedName[1])
    : regularName?.[1] || defaultFilename;
  const url = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);
  return filename;
}
