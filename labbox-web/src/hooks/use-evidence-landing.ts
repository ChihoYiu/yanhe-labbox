import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  EVIDENCE_LANDING_EVENT,
  type EvidenceLandingHint,
  type EvidenceLandingState,
} from '@/hooks/use-evidence-jump';

export interface EvidencePanelState {
  quote: string;
  hint: EvidenceLandingHint;
}

export function useEvidenceLanding(ready: boolean) {
  const location = useLocation();
  const navigate = useNavigate();
  const locationState = (location.state as EvidenceLandingState | null)?.evidence;
  const [eventState, setEventState] = useState<
    EvidenceLandingState['evidence'] | null
  >(null);
  const state = locationState ?? eventState;
  const processed = useRef<number | null>(null);
  const timers = useRef<number[]>([]);
  const [panel, setPanel] = useState<EvidencePanelState | null>(null);

  useEffect(() => {
    const onLanding = (event: Event) => {
      const detail = (event as CustomEvent<EvidenceLandingState>).detail;
      if (detail?.evidence) setEventState(detail.evidence);
    };
    window.addEventListener(EVIDENCE_LANDING_EVENT, onLanding);
    return () => window.removeEventListener(EVIDENCE_LANDING_EVENT, onLanding);
  }, []);

  useEffect(() => {
    if (!ready || !state || processed.current === state.nonce) return;

    const frame = window.requestAnimationFrame(() => {
      processed.current = state.nonce;
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const behavior: ScrollBehavior = reduced ? 'auto' : 'smooth';
      let target: HTMLElement | null = null;

      if (state.location.kind === 'paragraph') {
        target = document.querySelector<HTMLElement>(
          `[data-paragraph-id="${state.location.pid}"]`,
        );
      } else if (state.location.kind === 'page') {
        target = document.querySelector<HTMLElement>(
          `[data-page="${state.location.page_number}"]`,
        );
      } else if (state.location.kind === 'paper') {
        target = document.querySelector<HTMLElement>('[data-paper-top]');
      }

      if (!target) {
        // 例如当前处于 PDF 视图、或目标段落未渲染：退到论文顶部并给出核对提示。
        target = document.querySelector<HTMLElement>('[data-paper-top]');
        if (!state.hint) {
          setPanel({ quote: state.quote, hint: 'cannotLocate' });
        }
      }

      if (target) {
        target.scrollIntoView({ behavior, block: 'center' });
        target.classList.add('animate-pulse-highlight');
        timers.current.push(
          window.setTimeout(() => target?.classList.remove('animate-pulse-highlight'), 1300),
        );
      }

      if (state.hint) {
        setPanel({ quote: state.quote, hint: state.hint });
      }

      if (locationState) {
        navigate(location.pathname, { replace: true, state: null });
      }
      if (eventState) setEventState(null);
    });

    return () => window.cancelAnimationFrame(frame);
  }, [ready, state, navigate, location.pathname, locationState, eventState]);

  useEffect(
    () => () => {
      timers.current.forEach((timer) => window.clearTimeout(timer));
    },
    [],
  );

  return { panel, dismiss: () => setPanel(null) };
}
