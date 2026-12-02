import { create } from 'zustand'
import type { RunEvent } from '../../api/runs.ts'
import { initialRunState, reduceRun, type RunState } from './runState.ts'

type RunStore = RunState & {
  /** Iteration picked in the timeline; null follows the run (see defaultIteration). */
  selectedIteration: number | null
  startRun: (runId: string) => void
  applyEvent: (event: RunEvent) => void
  selectIteration: (index: number | null) => void
  reset: () => void
}

export const useRunStore = create<RunStore>((set) => ({
  ...initialRunState(),
  selectedIteration: null,
  startRun: (runId) => set({ ...initialRunState(runId), selectedIteration: null }),
  applyEvent: (event) => set((state) => reduceRun(state, event)),
  selectIteration: (index) => set({ selectedIteration: index }),
  reset: () => set({ ...initialRunState(), selectedIteration: null }),
}))
