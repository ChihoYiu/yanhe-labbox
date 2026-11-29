import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { env } from '@/config/env';

export type TabKind = 'paper' | 'dataset' | 'analysis';
export type SelectedKind = 'box' | TabKind;

export interface WorkspaceTab {
  path: string;
  kind: TabKind;
  id: string;
  title: string;
}

export interface SelectedResource {
  box_id: string;
  kind: SelectedKind;
  id: string;
}

export interface AgentContext {
  id: string;
  box_id: string;
  paper_id: string;
  paper_title: string;
  page_number: number | null;
  paragraph_index: number | null;
  excerpt: string | null;
}

const MAX_TABS_PER_BOX = 8;

interface WorkspaceState {
  sidebarCollapsed: boolean;
  agentOpen: boolean;
  demoMode: boolean;
  selected: SelectedResource | null;
  activeBoxId: string | null;
  tabsByBox: Record<string, WorkspaceTab[]>;
  lastOpenedByBox: Record<string, string>;
  treeDrawerOpen: boolean;
  agentDrawerOpen: boolean;
  pulseResource: { box_id: string; id: string } | null;
  agentContext: AgentContext | null;
  setSidebarCollapsed: (collapsed: boolean) => void;
  setAgentOpen: (open: boolean) => void;
  setDemoMode: (enabled: boolean) => void;
  select: (resource: SelectedResource | null) => void;
  enterBox: (box_id: string) => void;
  openTab: (box_id: string, tab: WorkspaceTab) => void;
  renameTab: (box_id: string, id: string, title: string) => void;
  closeTab: (box_id: string, path: string) => void;
  dropTabs: (box_id: string, ids: string[]) => void;
  markBoxOpened: (box_id: string) => void;
  setTreeDrawerOpen: (open: boolean) => void;
  setAgentDrawerOpen: (open: boolean) => void;
  pulseResourceOnce: (box_id: string, id: string) => void;
  clearPulseResource: (box_id: string, id: string) => void;
  setAgentContext: (context: Omit<AgentContext, 'id'>) => void;
  clearAgentContext: () => void;
}

export const useWorkspace = create<WorkspaceState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      agentOpen: true,
      demoMode: env.VITE_DEMO_MODE,
      selected: null,
      activeBoxId: null,
      tabsByBox: {},
      lastOpenedByBox: {},
      treeDrawerOpen: false,
      agentDrawerOpen: false,
      pulseResource: null,
      agentContext: null,

      setSidebarCollapsed: (collapsed) => set({ sidebarCollapsed: collapsed }),
      setAgentOpen: (open) => set({ agentOpen: open }),
      setDemoMode: (enabled) => set({ demoMode: enabled }),
      select: (resource) => set({ selected: resource }),

      enterBox: (box_id) =>
        set((state) =>
          state.activeBoxId === box_id
            ? {}
            : {
                activeBoxId: box_id,
                selected: null,
                tabsByBox: {},
                pulseResource: null,
                agentContext: null,
              },
        ),

      openTab: (box_id, tab) =>
        set((state) => {
          const current = state.tabsByBox[box_id] ?? [];
          const existing = current.find((item) => item.path === tab.path);
          if (existing) {
            if (existing.title === tab.title) return state;
            return {
              tabsByBox: {
                ...state.tabsByBox,
                [box_id]: current.map((item) =>
                  item.path === tab.path ? { ...item, title: tab.title } : item,
                ),
              },
            };
          }
          const next = [...current, tab];
          return {
            tabsByBox: {
              ...state.tabsByBox,
              [box_id]:
                next.length > MAX_TABS_PER_BOX
                  ? next.slice(next.length - MAX_TABS_PER_BOX)
                  : next,
            },
          };
        }),

      renameTab: (box_id, id, title) =>
        set((state) => ({
          tabsByBox: {
            ...state.tabsByBox,
            [box_id]: (state.tabsByBox[box_id] ?? []).map((item) =>
              item.id === id ? { ...item, title } : item,
            ),
          },
        })),

      closeTab: (box_id, path) =>
        set((state) => ({
          tabsByBox: {
            ...state.tabsByBox,
            [box_id]: (state.tabsByBox[box_id] ?? []).filter(
              (item) => item.path !== path,
            ),
          },
        })),

      dropTabs: (box_id, ids) =>
        set((state) => ({
          tabsByBox: {
            ...state.tabsByBox,
            [box_id]: (state.tabsByBox[box_id] ?? []).filter(
              (item) => !ids.includes(item.id),
            ),
          },
        })),

      markBoxOpened: (box_id) =>
        set((state) => ({
          lastOpenedByBox: {
            ...state.lastOpenedByBox,
            [box_id]: new Date().toISOString(),
          },
        })),

      setTreeDrawerOpen: (open) => set({ treeDrawerOpen: open }),
      setAgentDrawerOpen: (open) => set({ agentDrawerOpen: open }),
      pulseResourceOnce: (box_id, id) => set({ pulseResource: { box_id, id } }),
      clearPulseResource: (box_id, id) =>
        set((state) =>
          state.pulseResource?.box_id === box_id && state.pulseResource.id === id
            ? { pulseResource: null }
            : {},
        ),
      setAgentContext: (context) =>
        set({ agentContext: { ...context, id: crypto.randomUUID() } }),
      clearAgentContext: () => set({ agentContext: null }),
    }),
    {
      name: 'labbox.workspace',
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        agentOpen: state.agentOpen,
        demoMode: state.demoMode,
        lastOpenedByBox: state.lastOpenedByBox,
      }),
    },
  ),
);