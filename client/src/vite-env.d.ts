/// <reference types="vite/client" />

interface Window {
  pywebview?: { api?: { save_excel?: (fileName: string, b64Data: string) => Promise<{ saved: boolean; cancelled?: boolean; path?: string; error?: string }> } };
}
