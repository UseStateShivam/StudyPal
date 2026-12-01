import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';

export const api = axios.create({
  baseURL: API_BASE_URL,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('studypal_token');
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('studypal_token');
      localStorage.removeItem('studypal_user');
      if (window.location.pathname !== '/login') {
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

export function getApiErrorMessage(err: unknown, fallback: string): string {
  const anyErr = err as {
    response?: {
      data?: {
        error?: { message?: string } | string;
        detail?: { message?: string } | string;
      };
    };
    message?: string;
  };

  const data = anyErr?.response?.data;
  if (data?.error) {
    if (typeof data.error === 'string') return data.error;
    if (data.error.message) return data.error.message;
  }
  if (data?.detail) {
    if (typeof data.detail === 'string') return data.detail;
    if (data.detail.message) return data.detail.message;
  }
  return anyErr?.message || fallback;
}

export async function openDocumentFile(documentId: string): Promise<void> {
  const res = await api.get(`/documents/${documentId}/file`, { responseType: 'blob' });
  const blobUrl = URL.createObjectURL(res.data);
  window.open(blobUrl, '_blank', 'noopener,noreferrer');
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
}
