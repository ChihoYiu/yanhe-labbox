import { Handle, Position, type NodeProps } from '@xyflow/react';
import { cn } from '@/lib/utils';
import type { PaperNode } from '@/lib/whiteboard';

export function PaperNodeCard({ data, selected }: NodeProps<PaperNode>) {
  return (
    <div className="relative">
      <div
        className={cn(
          'w-[200px] overflow-hidden rounded-lg border bg-surface transition-shadow duration-fast ease-out',
          selected ? 'border-accent shadow-md' : 'border-border shadow-sm hover:shadow-md',
        )}
      >
        <span
          className="block h-[3px] w-full"
          style={{ background: data.color }}
          aria-hidden
        />
        <div className="px-3 pb-2.5 pt-3">
          <p className="line-clamp-2 text-[13px] font-medium leading-snug text-ink">
            {data.label || '未命名文献'}
          </p>
          <p className="lab-mono mt-1.5 flex items-center gap-1.5 text-[10px] text-ink-muted">
            <span className="nums">{data.year || '——'}</span>
            <span aria-hidden>·</span>
            <span className="truncate">{data.author || '未署名'}</span>
          </p>
          <span
            className="mt-2 inline-flex items-center gap-1.5 text-[10px]"
            style={{ color: data.color }}
          >
            <span
              className="h-1.5 w-1.5 rotate-45 rounded-[1px]"
              style={{ background: data.color }}
              aria-hidden
            />
            {data.direction}
          </span>
        </div>
      </div>
      <Handle
        id="target"
        type="target"
        position={Position.Left}
        isConnectable
        className="!h-4 !w-4 !border-[3px] !border-surface"
        style={{ background: data.color }}
      />
      <Handle
        id="source"
        type="source"
        position={Position.Right}
        isConnectable
        className="!h-4 !w-4 !border-[3px] !border-surface"
        style={{ background: data.color }}
      />
    </div>
  );
}