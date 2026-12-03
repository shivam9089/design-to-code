import { create } from 'zustand'
import type { Region, RunEvent } from '../../api/runs.ts'
import { initialRunState, reduceRun, type RunState } from './runState.ts'

type RunStore = RunState & {
  /** Iteration picked in the timeline; null follows the run (see defaultIteration). */
  selectedIteration: number | null
  /** Review: the user is drawing a region on the preview to refine. */
  refining: boolean
  region: Region | null
  setRefining: (on: boolean) => void
  setRegion: (region: Region | null) => void
  startRun: (runId: string) => void
  applyEvent: (event: RunEvent) => void
  selectIteration: (index: number | null) => void
  reset: () => void
}

export const useRunStore = create<RunStore>((set) => ({
  ...initialRunState(),
  selectedIteration: null,
  refining: false,
  region: null,
  setRefining: (on) => set({ refining: on, region: null, selectedIteration: null }),
  setRegion: (region) => set({ region }),
  startRun: (runId) =>
    set({ ...initialRunState(runId), selectedIteration: null, refining: false, region: null }),
  applyEvent: (event) => set((state) => reduceRun(state, event)),
  selectIteration: (index) => set({ selectedIteration: index }),
  reset: () => set({ ...initialRunState(), selectedIteration: null, refining: false, region: null }),
}))
