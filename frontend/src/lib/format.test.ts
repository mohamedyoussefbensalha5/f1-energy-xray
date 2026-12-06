import { describe, expect, it } from 'vitest'
import type { TraceColumns } from '../api/types'
import { distanceTicks, fmt, fmtLapTime, fmtRange, nearestIndex, toMapSegments, toXrayPoints } from './format'

const cols: TraceColumns = {
  t: [0, 0.1, 0.2, 0.3],
  dist: [0, 10, 20, 30],
  v: [200, 210, 220, 215],
  a: [1, 1, 1, -1],
  throttle: [100, 100, 100, 0],
  brake: [0, 0, 0, 1],
  p_elec_kw: [300, 320, -50, null],
  p_lo_kw: [250, 280, -90, null],
  p_hi_kw: [340, 350, -20, null],
  state: ['deploy', 'deploy', 'harvest_ft', 'brake_part'],
  x: [0, 10, 20, 20],
  y: [0, 0, 0, 10],
}

describe('formatting', () => {
  it('formats numbers, missing values and ranges', () => {
    expect(fmt(4.1863, 2, 'MJ')).toBe('4.19 MJ')
    expect(fmt(null)).toBe('—')
    expect(fmt(Number.NaN)).toBe('—')
    expect(fmtRange(3.48, 4.66, 2, 'MJ')).toBe('3.48–4.66 MJ')
    expect(fmtRange(null, 4)).toBe('—')
  })

  it('formats lap times as m:ss.sss', () => {
    expect(fmtLapTime(81.786)).toBe('1:21.786')
    expect(fmtLapTime(29.5)).toBe('29.500')
    expect(fmtLapTime(null)).toBe('—')
  })
})

describe('toXrayPoints', () => {
  const pts = toXrayPoints(cols)

  it('keeps one row per sample with the power band', () => {
    expect(pts).toHaveLength(4)
    expect(pts[0].band).toEqual([250, 340])
    expect(pts[3].band).toBeNull()
    expect(pts[3].brake).toBe(100)
  })

  it('splits speed by state and joins segments at state changes', () => {
    expect(pts[0].v_deploy).toBe(200)
    expect(pts[0].v_harvest_ft).toBeNull()
    // sample 2 starts a harvest segment and also closes the deploy segment
    expect(pts[2].v_harvest_ft).toBe(220)
    expect(pts[2].v_deploy).toBe(220)
    expect(pts[3].v_brake_part).toBe(215)
    expect(pts[3].v_harvest_ft).toBe(215)
  })
})

describe('toMapSegments', () => {
  it('groups consecutive states and flips Y for SVG', () => {
    const { segments, viewBox } = toMapSegments(cols.x!, cols.y!, cols.state)
    expect(segments.map((s) => s.state)).toEqual(['deploy', 'harvest_ft', 'brake_part'])
    expect(segments[0].points).toBe('0.0,10.0 10.0,10.0 20.0,10.0') // joined to next segment
    expect(viewBox.split(' ').map(Number)[2]).toBeGreaterThan(20)
  })

  it('handles an empty path', () => {
    expect(toMapSegments([], [], []).segments).toEqual([])
  })
})

describe('nearestIndex', () => {
  it('finds the closest sample in a sorted array', () => {
    expect(nearestIndex([0, 10, 20, 30], 14)).toBe(1)
    expect(nearestIndex([0, 10, 20, 30], 16)).toBe(2)
    expect(nearestIndex([0, 10, 20, 30], -5)).toBe(0)
    expect(nearestIndex([0, 10, 20, 30], 99)).toBe(3)
  })
})

describe('distanceTicks', () => {
  it('gives round ticks for a lap and for a short trace', () => {
    expect(distanceTicks(5793)).toEqual([0, 1000, 2000, 3000, 4000, 5000])
    expect(distanceTicks(2200)).toEqual([0, 500, 1000, 1500, 2000])
  })
})
