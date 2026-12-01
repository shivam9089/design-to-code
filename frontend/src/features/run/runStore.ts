import { create } from 'zustand'
import type { RunEvent } from '../../api/runs.ts'
import { initialRunState, reduceRun, type RunState } from './runState.ts'

type RunStore = RunState & {
  startRun: (runId: string) => void
  applyEvent: (event: RunEvent) => void
  reset: () => void
}

export const useRunStore = create<RunStore>((set) => ({
  ...initialRunState(),
  startRun: (runId) => set(initialRunState(runId)),
  applyEvent: (event) => set((state) => reduceRun(state, event)),
  reset: () => set(initialRunState()),
}))
