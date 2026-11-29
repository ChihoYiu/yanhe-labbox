import { useCallback, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type { ErrorInfo, Evidence, Paper } from '@/contracts/domain';
import { services } from '@/services';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { toast } from '@/components/ui/toast';
import { EVIDENCE_COPY } from '@/lib/copy/evidence';
import {
  resolveEvidenceLocation,
  type EvidenceLocation,
  type EvidenceTarget,
} from '@/components/agent/evidence-locate';

export interface EvidenceJumpInput {
  evidence_id: string;
  hint?: { quote?: string };
}

export type EvidenceLandingHint = 'crossPage' | 'cannotLocate';

export interface EvidenceLandingState {
  evidence: {
    span: Evidence;
    location: EvidenceLocation;
    quote: string;
    hint: EvidenceLandingHint | null;
    nonce: number;
  };
}

export interface UseEvidenceJumpResult {
  jump: () => void;
  isLoading: boolean;
  error: ErrorInfo | null;
  /** 预览卡数据；与 jump 共用同一份查询缓存。 */
  span: Evidence | undefined;
  paper: Paper | undefined;
  /** 片段或所属论文缺失（404），用于预览缺失态。 */
  sourceMissing: boolean;
}

const SPAN_STALE_MS = 5 * 60_000;

/** 同一论文页内的引用跳转不能靠 router state（同路径导航不会触发落地 effect）。 */
export const EVIDENCE_LANDING_EVENT = 'labbox:evidence-landing';

function toErrorInfo(error: unknown): ErrorInfo | null {
  if (!error) return null;
  if (error instanceof ApiCallError) {
    return {
      code: error.code,
      message: error.message,
      details: null,
      retryable: error.retryable,
    };
  }
  return {
    code: 'INTERNAL',
    message: errorMessage(error, '引用加载失败。'),
    details: null,
    retryable: true,
  };
}

export function useEvidenceJump({
  evidence_id,
  hint,
}: EvidenceJumpInput): UseEvidenceJumpResult {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [jumping, setJumping] = useState(false);

  const spanKey = useMemo(() => ['evidence-span', evidence_id] as const, [evidence_id]);
  const spanQuery = useQuery({
    queryKey: spanKey,
    queryFn: ({ signal }) =>
      services.papers.getEvidenceSpan(evidence_id, { signal }).then(unwrap),
    enabled: Boolean(evidence_id),
    staleTime: SPAN_STALE_MS,
    retry: false,
  });

  const paperKey = ['paper', spanQuery.data?.paper_id ?? ''] as const;
  const paperQuery = useQuery({
    queryKey: paperKey,
    queryFn: ({ signal }) =>
      services.papers.getPaper(spanQuery.data!.paper_id, { signal }).then(unwrap),
    enabled: Boolean(spanQuery.data?.paper_id),
    staleTime: SPAN_STALE_MS,
    retry: false,
  });

  const jump = useCallback(() => {
    const quoteHint = hint?.quote;
    void (async () => {
      setJumping(true);
      try {
        const span = await queryClient.ensureQueryData({
          queryKey: spanKey,
          queryFn: ({ signal }) =>
            services.papers.getEvidenceSpan(evidence_id, { signal }).then(unwrap),
          staleTime: SPAN_STALE_MS,
        });

        let paper: Paper;
        try {
          paper = await queryClient.ensureQueryData({
            queryKey: ['paper', span.paper_id] as const,
            queryFn: ({ signal }) =>
              services.papers.getPaper(span.paper_id, { signal }).then(unwrap),
            staleTime: SPAN_STALE_MS,
          });
        } catch {
          toast('error', EVIDENCE_COPY.jump.paperMissing);
          return;
        }

        const quote = quoteHint?.trim() || span.text;
        const target: EvidenceTarget = {
          paper_id: span.paper_id,
          page_start: span.page_start,
          page_end: span.page_end,
          paragraph_index: span.paragraph_index,
          quote,
        };

        const crossPage =
          span.page_start !== null &&
          span.page_end !== null &&
          span.page_start !== span.page_end;

        let location: EvidenceLocation;
        let landingHint: EvidenceLandingHint | null = null;

        if (crossPage && span.page_start !== null) {
          landingHint = 'crossPage';
          const range: [number, number] = [
            Math.min(span.page_start, span.page_end ?? span.page_start),
            Math.max(span.page_start, span.page_end ?? span.page_start),
          ];
          location = paper.pages.some((page) => page.page_number === span.page_start)
            ? { kind: 'page', page_number: span.page_start, page_range: range }
            : { kind: 'paper', page_range: range };
        } else {
          location = resolveEvidenceLocation(paper, target);
          if (location.kind === 'paper' || location.kind === 'unavailable') {
            landingHint = 'cannotLocate';
            if (location.kind === 'unavailable') {
              location = { kind: 'paper', page_range: null };
            }
          }
        }

        const landing: EvidenceLandingState = {
          evidence: {
            span,
            location,
            quote,
            hint: landingHint,
            nonce: Date.now(),
          },
        };
        const targetPath = `/box/${span.box_id}/paper/${span.paper_id}`;
        if (window.location.pathname === targetPath) {
          window.dispatchEvent(
            new CustomEvent(EVIDENCE_LANDING_EVENT, { detail: landing }),
          );
          return;
        }
        navigate(targetPath, { state: landing });
      } catch (cause) {
        if (cause instanceof ApiCallError && cause.code === 'NOT_FOUND') {
          toast('error', EVIDENCE_COPY.jump.spanMissing);
        } else {
          toast('error', '引用加载失败', errorMessage(cause));
        }
      } finally {
        setJumping(false);
      }
    })();
  }, [evidence_id, hint, navigate, queryClient, spanKey]);

  return {
    jump,
    isLoading: spanQuery.isPending || jumping,
    error: toErrorInfo(spanQuery.error),
    span: spanQuery.data,
    paper: paperQuery.data,
    sourceMissing: Boolean(spanQuery.error) || Boolean(paperQuery.error),
  };
}
