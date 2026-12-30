export type SequenceAnnotation = { id: string; feature_id: string; segment_index: number; name: string; start: number; end: number; direction: number; color: string };

export function checkedAnnotations(packet: Record<string, any>): SequenceAnnotation[] {
  const sequence = packet.sequence;
  if (typeof sequence !== 'string' || !sequence.length || !/^[ACGTRYSWKMBDHVN]+$/.test(sequence) || sequence.length !== packet.record?.length_bp) throw new Error('The sequence and record length do not agree.');
  return packet.annotations.map((a: SequenceAnnotation) => {
    if (!Number.isInteger(a.start) || !Number.isInteger(a.end) || a.start < 0 || a.end > sequence.length || a.end <= a.start || ![-1, 0, 1].includes(a.direction)) throw new Error('A feature has invalid coordinates. The map was not drawn.');
    const feature = packet.record.features.find((f: any) => f.id === a.feature_id);
    const segment = feature?.segments[a.segment_index];
    if (!segment || segment.coordinate_status !== 'exact' || segment.external_reference || segment.start_bp !== a.start || segment.end_bp !== a.end || (segment.strand === 1 || segment.strand === -1 ? segment.strand : 0) !== a.direction) throw new Error('A map feature does not match its original annotation.');
    return { ...a, id: `ampilot-${a.feature_id}-part-${a.segment_index}` };
  });
}

export function coordinateLabel(start: number, end: number) { return `${(start + 1).toLocaleString()}–${end.toLocaleString()} bp`; }
export function strandLabel(strand: number | null) { return strand === 1 ? 'Forward (+)' : strand === -1 ? 'Reverse (−)' : 'Direction unspecified'; }

export function selectionLabel(selection: { start?: number; end?: number; length?: number; clockwise?: boolean; viewer?: string }, length: number) {
  let { start, end } = selection;
  if (start == null || end == null || start === end || !Number.isInteger(start) || !Number.isInteger(end) || start < 0 || start >= length || end < 0 || end > length) return '';
  if (selection.viewer === 'LINEAR' && start > end) [start, end] = [end, start];
  else if (selection.clockwise === false) [start, end] = [end, start];
  if (start < end) return `${coordinateLabel(start, end)} · ${end - start} bases`;
  return `${coordinateLabel(start, length)}${end ? ' + ' + coordinateLabel(0, end) : ''} · crosses the origin`;
}
