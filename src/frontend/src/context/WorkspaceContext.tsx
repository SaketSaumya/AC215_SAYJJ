// MOCK: workspaces are not part of the backend yet (one dev user, no organisations). Kept from the design so the
// switcher works; replace with a real API when multi-user sessions land.
import { createContext, useContext, useState, type ReactNode } from 'react';
import { MOCK_WORKSPACES, type Workspace } from '../lib/mocks';

export type { Workspace };

interface WorkspaceValue {
  workspaces: Workspace[];
  current: Workspace;
  switchTo: (id: string) => void;
  add: (name: string) => void;
  remove: (id: string) => void;
}

const Ctx = createContext<WorkspaceValue>({
  workspaces: MOCK_WORKSPACES,
  current: MOCK_WORKSPACES[0],
  switchTo: () => {},
  add: () => {},
  remove: () => {},
});

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>(MOCK_WORKSPACES);
  const [currentId, setCurrentId] = useState(MOCK_WORKSPACES[0].id);
  const current = workspaces.find(w => w.id === currentId) ?? workspaces[0];

  const add = (name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    const id = `${trimmed.toLowerCase().replace(/\s+/g, '-')}-${Date.now()}`;
    setWorkspaces(prev => [...prev, { id, name: trimmed, plan: 'Free', status: 'idle' }]);
    setCurrentId(id);
  };

  const remove = (id: string) => {
    if (workspaces.length <= 1) return;
    setWorkspaces(prev => prev.filter(w => w.id !== id));
    if (currentId === id) setCurrentId(workspaces.find(w => w.id !== id)!.id);
  };

  return (
    <Ctx.Provider value={{ workspaces, current, switchTo: setCurrentId, add, remove }}>{children}</Ctx.Provider>
  );
}

export const useWorkspace = () => useContext(Ctx);
