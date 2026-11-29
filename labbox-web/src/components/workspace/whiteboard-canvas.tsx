import { useRef } from 'react';
import {
  Background,
  ConnectionMode,
  Controls,
  ReactFlow,
  type Edge,
  type EdgeChange,
  type NodeChange,
  type NodeTypes,
  type ReactFlowInstance,
  type Connection,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import type { PaperNode } from '@/lib/whiteboard';
import { PaperNodeCard } from './whiteboard-node';
import { RoutedEdge } from './routed-edge';

const nodeTypes = { paper: PaperNodeCard } as NodeTypes;
const edgeTypes = { routed: RoutedEdge };

interface WhiteboardCanvasProps {
  nodes: PaperNode[];
  edges: Edge[];
  colorMode: 'light' | 'dark';
  onNodesChange: (changes: NodeChange<PaperNode>[]) => void;
  onEdgesChange: (changes: EdgeChange[]) => void;
  onConnect: (connection: Connection) => void;
  onConnectStart: () => void;
  onConnectEnd: () => void;
  onNodesDelete: (nodes: PaperNode[]) => void;
  onDropPaper: (paperId: string, position: { x: number; y: number }) => void;
  onNodeDoubleClick: (node: PaperNode) => void;
}

export function WhiteboardCanvas({
  nodes,
  edges,
  colorMode,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onConnectStart,
  onConnectEnd,
  onNodesDelete,
  onDropPaper,
  onNodeDoubleClick,
}: WhiteboardCanvasProps) {
  const instanceRef = useRef<ReactFlowInstance<PaperNode, Edge> | null>(null);

  return (
    <div
      className="h-full w-full"
      onDragOver={(event) => {
        if (event.dataTransfer.types.includes('application/x-labbox-paper')) {
          event.preventDefault();
          event.dataTransfer.dropEffect = 'copy';
        }
      }}
      onDrop={(event) => {
        const paperId = event.dataTransfer.getData('application/x-labbox-paper');
        if (!paperId || !instanceRef.current) return;
        event.preventDefault();
        onDropPaper(
          paperId,
          instanceRef.current.screenToFlowPosition({
            x: event.clientX,
            y: event.clientY,
          }),
        );
      }}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        colorMode={colorMode}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={onConnect}
        onConnectStart={onConnectStart}
        onConnectEnd={onConnectEnd}
        onNodesDelete={onNodesDelete}
        onNodeDoubleClick={(_, node) => onNodeDoubleClick(node as PaperNode)}
        onInit={(instance) => {
          instanceRef.current = instance;
        }}
        connectionMode={ConnectionMode.Loose}
        defaultViewport={{ x: 0, y: 0, zoom: 1 }}
        minZoom={0.3}
        maxZoom={1.6}
        deleteKeyCode={['Backspace', 'Delete']}
        proOptions={{ hideAttribution: true }}
        className="h-full w-full"
      >
        <Background gap={20} size={1} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
