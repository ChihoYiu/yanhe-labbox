const API_KEY_STORAGE = 'labbox.llm.api_key';

export function getLlmApiKey(): string {
  try {
    return sessionStorage.getItem(API_KEY_STORAGE) ?? '';
  } catch {
    return '';
  }
}

export function saveLlmApiKey(value: string): void {
  try {
    sessionStorage.setItem(API_KEY_STORAGE, value.trim());
  } catch {
    // Session storage can be unavailable in hardened browsers; the request still
    // carries the in-memory value for this submission.
  }
}

export function clearLlmApiKey(): void {
  try {
    sessionStorage.removeItem(API_KEY_STORAGE);
  } catch {
    // ignore
  }
}

export function llmRequestHeaders(): Record<string, string> {
  const key = getLlmApiKey();
  return key ? { 'X-LLM-API-Key': key } : {};
}
