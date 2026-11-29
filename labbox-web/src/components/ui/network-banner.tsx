import { useEffect, useRef } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { WifiOff } from 'lucide-react';
import { useOnline } from '@/hooks/use-online';
import { DURATION, EASE_STANDARD } from '@/lib/motion';
import { cn } from '@/lib/utils';
import { toast } from '@/components/ui/toast';

interface NetworkBannerProps {
  forceVisible?: boolean;
  className?: string;
}

export function NetworkBanner({ forceVisible = false, className }: NetworkBannerProps) {
  const online = useOnline();
  const wasOnline = useRef(online);

  useEffect(() => {
    if (online && !wasOnline.current) {
      toast('success', '网络已恢复', '请求会自动继续。');
    }
    wasOnline.current = online;
  }, [online]);

  const visible = !online || forceVisible;

  return (
    <AnimatePresence initial={false}>
      {visible ? (
        <motion.div
          key="network-banner"
          role="status"
          aria-live="polite"
          initial={{ opacity: 0, y: -4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: DURATION.base, ease: EASE_STANDARD }}
          className={cn(
            'flex items-center justify-center gap-2 border-b border-warn-border bg-surface px-4 py-2 text-xs text-warn',
            className,
          )}
        >
          <WifiOff className="h-3.5 w-3.5" aria-hidden />
          网络已断开，正在等待恢复
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}