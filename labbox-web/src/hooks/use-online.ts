import { useSyncExternalStore } from 'react';
import { onlineManager } from '@tanstack/react-query';

if (typeof navigator !== 'undefined') {
  onlineManager.setOnline(navigator.onLine);
}

export function useOnline(): boolean {
  return useSyncExternalStore(
    (onStoreChange) => onlineManager.subscribe(onStoreChange),
    () => onlineManager.isOnline(),
    () => true,
  );
}