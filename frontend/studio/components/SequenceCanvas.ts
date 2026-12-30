import React from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { SeqViz, type SeqVizProps } from 'seqviz';

class SequenceBoundary extends React.Component<{ onError: (message: string) => void; children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError('The sequence viewer could not render this record. Its source file is preserved.'); }
  render() { return this.state.failed ? null : this.props.children; }
}

export function sequenceCanvas(element: HTMLElement, onError: (message: string) => void) {
  const root: Root = createRoot(element);
  return {
    render: (props: SeqVizProps) => root.render(React.createElement(SequenceBoundary, { onError, children: React.createElement(SeqViz, props) })),
    destroy: () => root.unmount(),
  };
}
