/** Rough width of a label in the roadmap (12px Inter), so labels can be placed without measuring each one. */
const LABEL_MAX = 180;
/** The first line is 12px, the date under it 11px. */
const labelWidth = ([name, when]: string[]) => Math.min(LABEL_MAX, Math.max(name.length * 6.9, when.length * 6) + 8);

/** Puts [start, end] ranges on as few rows as possible, in the given order, so none on the same row overlap. */
export function stack(ranges: { start: number; end: number }[], gap: number): number[] {
  const ends: number[] = [];
  return ranges.map(({ start, end }) => {
    const free = ends.findIndex((e) => start >= e + gap);
    const row = free === -1 ? ends.length : free;
    ends[row] = end;
    return row;
  });
}

export interface PlacedLabel {
  left: number;
  width: number;
  /** The side of the label its marker is on, so a name that was moved aside still leans to it. */
  align: 'left' | 'center' | 'right';
}

/**
 * One line of milestone names: each in turn (most important first) is centred under its marker, or moved aside when that
 * is enough to stay clear of the others and of the today line. One that finds no room gets null: its marker stays.
 */
export function placeLabels(items: { x: number; lines: string[] }[], trackWidth: number, today: number | null): (PlacedLabel | null)[] {
  const placed: PlacedLabel[] = [];
  return items.map(({ x, lines }) => {
    const width = labelWidth(lines);
    const free = [x - width / 2, x - 8, x - width + 8, ...(today === null ? [] : [x >= today ? today + 4 : today - 4 - width])]
      .map((left) => Math.min(Math.max(0, left), Math.max(0, trackWidth - width)))
      .find((left) => x >= left - 6 && x <= left + width + 6 && (today === null || left + width <= today - 3 || left >= today + 3) && placed.every((o) => left >= o.left + o.width + 10 || left + width + 10 <= o.left));
    if (free === undefined) return null;
    const share = (x - free) / width;
    const label: PlacedLabel = { left: free, width, align: share < 0.3 ? 'left' : share > 0.7 ? 'right' : 'center' };
    placed.push(label);
    return label;
  });
}
