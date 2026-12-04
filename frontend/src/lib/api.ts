import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api/v1';

// Clear any legacy auth keys so stale sessions never interfere with the open MVP workspace
try {
  localStorage.removeItem('studypal_token');
  localStorage.removeItem('studypal_user');
} catch {
  // Ignore storage access errors in restricted contexts
}

export const api = axios.create({
  baseURL: API_BASE_URL,
});

export function getApiErrorMessage(err: unknown, fallback: string): string {
  const anyErr = err as {
    response?: {
      data?:
        | string
        | {
            error?: { message?: string } | string;
            detail?: { message?: string } | string;
          };
    };
    message?: string;
  };

  const data = anyErr?.response?.data;
  if (typeof data === 'string') {
    const trimmed = data.trim();
    if (trimmed) {
      if (trimmed.includes('FUNCTION_INVOCATION_TIMEOUT') || trimmed.includes('An error occurred with your deployment')) {
        return 'Serverless execution timed out while indexing this large PDF. Refresh the document card and click "Finish Indexing" to resume from saved passages without re-uploading.';
      }
      return trimmed.length > 220 ? `${trimmed.slice(0, 220)}...` : trimmed;
    }
  } else if (data) {
    if (data.error) {
      if (typeof data.error === 'string') return data.error;
      if (data.error.message) return data.error.message;
    }
    if (data.detail) {
      if (typeof data.detail === 'string') return data.detail;
      if (data.detail.message) return data.detail.message;
    }
  }
  return anyErr?.message || fallback;
}

export function openDocumentFile(documentId: string): void {
  const cleanBase = API_BASE_URL.replace(/\/+$/, '');
  window.open(`${cleanBase}/documents/${documentId}/file`, '_blank', 'noopener,noreferrer');
}
