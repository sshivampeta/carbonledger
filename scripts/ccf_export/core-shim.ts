// Minimal stand-in for @cloud-carbon-footprint/core: only the constants the
// coefficient files import. The helper functions are never called by the export.
export * from './ccf/packages/core/src/compute/ComputeProcessorTypes'
export { US_NERC_REGIONS_EMISSIONS_FACTORS } from './ccf/packages/core/src/FootprintEstimationConstants'
export const getAverage = (a: number[]) =>
  a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0
export const getWattsByAverageOrMedian = (_p: unknown, a: number[]) => getAverage(a)
export enum EstimateUnknownUsageBy {
  COST = 'cost',
  USAGE_AMOUNT = 'usageAmount',
}
