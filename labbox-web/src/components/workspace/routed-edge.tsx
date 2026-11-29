import {
  BaseEdge,
  EdgeLabelRenderer,
  getSmoothStepPath,
  useNodes,
  type EdgeProps,
} from '@xyflow/react';

const NODE_WIDTH = 200;
const NODE_HEIGHT = 132;
const MARGIN = 24;

function bounds(node: ReturnType<typeof useNodes>[number]) {
  const width = node.measured?.width ?? NODE_WIDTH;
  const height = node.measured?.height ?? NODE_HEIGHT;
  return {
    left: node.position.x,
    right: node.position.x + width,
    top: node.position.y,
    bottom: node.position.y + height,
    centerY: node.position.y + height / 2,
  };
}

/**
 * Horizontal edges that would cross an intermediate card are routed above or
 * below the whole blocking group instead of disappearing behind the node.
 */
export function RoutedEdge({
  id,
  source,
  target,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  style,
  label,
  labelStyle,
  interactionWidth,
}: EdgeProps) {
  const nodes = useNodes();
  const sourceNode = nodes.find((node) => node.id === source);
  const targetNode = nodes.find((node) => node.id === target);
  const sourceBox = sourceNode ? bounds(sourceNode) : null;
  const targetBox = targetNode ? bounds(targetNode) : null;

  const horizontal =
    Math.abs(sourceY - targetY) < 60 &&
    targetX > sourceX + 40 &&
    sourceBox &&
    targetBox;

  if (!horizontal) {
    const [path, labelX, labelY] = getSmoothStepPath({
      sourceX,
      sourceY,
      targetX,
      targetY,
      sourcePosition,
      targetPosition,
      borderRadius: 14,
      offset: 24,
    });
    return (
      <>
        <BaseEdge
          id={id}
          path={path}
          markerEnd={markerEnd}
          style={style}
          interactionWidth={interactionWidth}
        />
        {label ? (
          <EdgeLabelRenderer>
            <div
              style={{
                position: 'absolute',
                transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
                ...(labelStyle ?? {}),
              }}
              className="nodrag nopan rounded-sm border border-border bg-surface px-1.5 py-0.5 text-[10px]"
            >
              {label}
            </div>
          </EdgeLabelRenderer>
        ) : null}
      </>
    );
  }

  const corridorTop = Math.min(sourceY, targetY) - MARGIN;
  const corridorBottom = Math.max(sourceY, targetY) + MARGIN;
  const blockers = nodes
    .filter((node) => node.id !== source && node.id !== target)
    .map(bounds)
    .filter(
      (box) =>
        box.left < targetX - 12 &&
        box.right > sourceX + 12 &&
        box.top < corridorBottom &&
        box.bottom > corridorTop,
    );

  if (blockers.length === 0) {
    const [path, labelX, labelY] = getSmoothStepPath({
      sourceX,
      sourceY,
      targetX,
      targetY,
      sourcePosition,
      targetPosition,
      borderRadius: 16,
      offset: 24,
    });
    return (
      <>
        <BaseEdge
          id={id}
          path={path}
          markerEnd={markerEnd}
          style={style}
          interactionWidth={interactionWidth}
        />
        {label ? (
          <EdgeLabelRenderer>
            <div
              style={{
                position: 'absolute',
                transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
                ...(labelStyle ?? {}),
              }}
              className="nodrag nopan rounded-sm border border-border bg-surface px-1.5 py-0.5 text-[10px]"
            >
              {label}
            </div>
          </EdgeLabelRenderer>
        ) : null}
      </>
    );
  }

  const above = Math.min(...blockers.map((box) => box.top)) - 34;
  const below = Math.max(...blockers.map((box) => box.bottom)) + 34;
  const midpoint = (sourceY + targetY) / 2;
  const routeY =
    Math.abs(midpoint - above) <= Math.abs(midpoint - below) ? above : below;

  const bend = 18;
  const startX = sourceX + bend;
  const endX = targetX - bend;
  const path = [
    `M ${sourceX} ${sourceY}`,
    `L ${startX} ${sourceY}`,
    `Q ${startX + 6} ${sourceY} ${startX + 6} ${sourceY + (routeY > sourceY ? 6 : -6)}`,
    `L ${startX + 6} ${routeY}`,
    `L ${endX - 6} ${routeY}`,
    `Q ${endX - 6} ${targetY + (routeY > targetY ? 6 : -6)} ${endX} ${targetY}`,
    `L ${targetX} ${targetY}`,
  ].join(' ');

  const labelX = (sourceX + targetX) / 2;
  const labelY = routeY + (routeY < midpoint ? -12 : 14);

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        style={{ ...style, strokeLinejoin: 'round' }}
        interactionWidth={interactionWidth}
      />
      {label ? (
        <EdgeLabelRenderer>
          <div
            style={{
              position: 'absolute',
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              ...(labelStyle ?? {}),
            }}
            className="nodrag nopan rounded-sm border border-border bg-surface px-1.5 py-0.5 text-[10px]"
          >
            {label}
          </div>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}
