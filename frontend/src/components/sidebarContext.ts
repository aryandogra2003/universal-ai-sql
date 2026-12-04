import { createContext, useContext } from 'react'

export type SidebarState = { open: boolean; toggle: () => void }

export const SidebarContext = createContext<SidebarState>({ open: true, toggle: () => {} })

/** Whether the sidebar is showing, and a toggle; pages show their own toggle when it's hidden. */
export function useSidebar(): SidebarState {
  return useContext(SidebarContext)
}
