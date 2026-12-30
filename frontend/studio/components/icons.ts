/* Line icons, drop-in for the pixel set.
 *
 * Same names, same props, same call sites: only the geometry changed, from filled crispEdges
 * blocks on a 24px grid to 1.5px stroked paths with round caps. That is the whole reason this
 * file is shaped like the old one -- every import keeps working and no component had to be
 * edited to stop being pixel art.
 *
 * Drawing rules, so a later addition does not stand out:
 *   24x24 box, 2px of optical padding, so the artwork lives in 20x20.
 *   stroke 1.5, round caps and joins, no fills.
 *   geometry on the half-pixel grid where a line is axis-aligned, so it stays crisp at 1x.
 *   one idea per icon; if it needs a third element it is the wrong icon.
 */
import { defineComponent, h, type PropType } from 'vue';

export type IconName = keyof typeof paths;

/* Each entry is the `d` of one or more paths. Circles are drawn as arcs so the whole set is
 * one element type and the renderer stays a single map. */
const paths = {
  Archive: ['M3 7h18v3H3z', 'M5 10v9h14v-9', 'M10 14h4'],
  ArrowDown: ['M12 5v14', 'M6 13l6 6 6-6'],
  ArrowLeft: ['M19 12H5', 'M11 6l-6 6 6 6'],
  ArrowUp: ['M12 19V5', 'M6 11l6-6 6 6'],
  ArrowUpDown: ['M7 4v16', 'M4 7l3-3 3 3', 'M17 20V4', 'M14 17l3 3 3-3'],
  ArrowUpRight: ['M7 17L17 7', 'M8 7h9v9'],
  BookOpen: ['M12 7v13', 'M12 7C10.5 5.7 8.6 5 6 5H3v12h3c2.6 0 4.5.7 6 2', 'M12 7c1.5-1.3 3.4-2 6-2h3v12h-3c-2.6 0-4.5.7-6 2'],
  Bookmark: ['M7 4h10v16l-5-4-5 4z'],
  Check: ['M5 12.5l4.5 4.5L19 7.5'],
  ChevronDown: ['M6 9.5l6 6 6-6'],
  ChevronLeft: ['M14.5 6l-6 6 6 6'],
  ChevronRight: ['M9.5 6l6 6-6 6'],
  CircleHelp: ['M12 3a9 9 0 100 18 9 9 0 000-18z', 'M9.6 9.3a2.5 2.5 0 014.7 1.1c0 1.7-2.3 2-2.3 3.6', 'M12 17.2v.01'],
  Columns: ['M4 4h16v16H4z', 'M12 4v16'],
  Copy: ['M9 9h11v11H9z', 'M15 5H4v11h1'],
  Database: ['M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3z', 'M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6', 'M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3'],
  Download: ['M12 4v11', 'M7.5 11l4.5 4.5 4.5-4.5', 'M4.5 19.5h15'],
  ExternalLink: ['M13 5h6v6', 'M19 5l-8.5 8.5', 'M17 14v5H5V7h5'],
  FileCheck: ['M6 3h8l5 5v13H6z', 'M14 3v5h5', 'M9 15l2 2 4-4'],
  FileSpreadsheet: ['M6 3h8l5 5v13H6z', 'M14 3v5h5', 'M9 13h8', 'M9 17h8', 'M13 13v6'],
  FileText: ['M6 3h8l5 5v13H6z', 'M14 3v5h5', 'M9 13h7', 'M9 17h5'],
  FlaskConical: ['M10 3h4', 'M11 3v6.5L5.5 18a2 2 0 001.7 3h9.6a2 2 0 001.7-3L13 9.5V3', 'M8 15h8'],
  FolderOpen: ['M3 8V6a1 1 0 011-1h5l2 2h7a1 1 0 011 1v2', 'M3 8h18l-2 11H5z'],
  History: ['M4 12a8 8 0 108-8 8 8 0 00-6.5 3.4', 'M4 4v4h4', 'M12 8v4.5l3 1.8'],
  List: ['M8 6h13', 'M8 12h13', 'M8 18h13', 'M4 6v.01', 'M4 12v.01', 'M4 18v.01'],
  LoaderCircle: ['M12 4a8 8 0 018 8'],
  Moon: ['M20 14.5A8.5 8.5 0 019.5 4 8.5 8.5 0 1020 14.5z'],
  MoreHorizontal: ['M6 12v.01', 'M12 12v.01', 'M18 12v.01'],
  PanelLeftClose: ['M4 4h16v16H4z', 'M10 4v16', 'M16.5 9.5L14 12l2.5 2.5'],
  PanelLeftOpen: ['M4 4h16v16H4z', 'M10 4v16', 'M14 9.5l2.5 2.5L14 14.5'],
  PanelRight: ['M4 4h16v16H4z', 'M15 4v16'],
  Paperclip: ['M19 11.5l-7.6 7.6a4.5 4.5 0 01-6.4-6.4l8-8a3 3 0 014.3 4.3l-7.9 7.9a1.5 1.5 0 01-2.2-2.1l7.2-7.2'],
  Pause: ['M9 5v14', 'M15 5v14'],
  Pencil: ['M16.5 4.5l3 3', 'M5 19h3.5L19 8.5a1.8 1.8 0 000-2.5l-1-1a1.8 1.8 0 00-2.5 0L5 15.5z'],
  Play: ['M8 5.5l10 6.5-10 6.5z'],
  Plus: ['M12 5.5v13', 'M5.5 12h13'],
  RotateCcw: ['M4 12a8 8 0 108-8 8 8 0 00-6.5 3.4', 'M4 4v4h4'],
  Save: ['M5 5h11l3 3v11H5z', 'M9 5v5h6V5', 'M9 19v-5h6v5'],
  Search: ['M11 4a7 7 0 100 14 7 7 0 000-14z', 'M16 16l4 4'],
  Trash: ['M3.5 6.5h17', 'M18.5 6.5V19a2 2 0 01-2 2h-9a2 2 0 01-2-2V6.5', 'M9 6.5V4.5a2 2 0 012-2h2a2 2 0 012 2v2', 'M10 11v6', 'M14 11v6'],
  MessageSquare: ['M20.5 14.5a2 2 0 01-2 2H8l-4.5 4V5a2 2 0 012-2h13a2 2 0 012 2z'],
  Settings: ['M12 9a3 3 0 100 6 3 3 0 000-6z', 'M19.4 14.5a1.6 1.6 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.6 1.6 0 00-2.7 1.1v.3a2 2 0 11-4 0v-.2a1.6 1.6 0 00-2.8-1.1l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.6 1.6 0 00-1.1-2.7h-.3a2 2 0 110-4h.2a1.6 1.6 0 001.1-2.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.6 1.6 0 002.7-1.1v-.3a2 2 0 114 0v.2a1.6 1.6 0 002.8 1.1l.1-.1a2 2 0 112.8 2.8l-.1.1a1.6 1.6 0 001.1 2.7h.3a2 2 0 110 4h-.2a1.6 1.6 0 00-1.4 1z'],
  Shuffle: ['M17 4l3 3-3 3', 'M17 14l3 3-3 3', 'M4 7h4l8 10h4', 'M4 17h4l2.2-2.8', 'M20 7h-4l-2.2 2.8'],
  SlidersHorizontal: ['M4 8h10', 'M18 8h2', 'M4 16h4', 'M12 16h8', 'M16 6v4', 'M10 14v4'],
  Square: ['M5 5h14v14H5z'],
  Sun: ['M12 8a4 4 0 100 8 4 4 0 000-8z', 'M12 3v2', 'M12 19v2', 'M3 12h2', 'M19 12h2', 'M5.6 5.6l1.4 1.4', 'M17 17l1.4 1.4', 'M18.4 5.6L17 7', 'M7 17l-1.4 1.4'],
  Upload: ['M12 20V9', 'M7.5 13L12 8.5l4.5 4.5', 'M4.5 4.5h15'],
  Waves: ['M3 8c1.5 0 1.5 1.6 3 1.6S7.5 8 9 8s1.5 1.6 3 1.6S13.5 8 15 8s1.5 1.6 3 1.6S19.5 8 21 8', 'M3 14c1.5 0 1.5 1.6 3 1.6S7.5 14 9 14s1.5 1.6 3 1.6S13.5 14 15 14s1.5 1.6 3 1.6S19.5 14 21 14'],
  X: ['M6 6l12 12', 'M18 6L6 18'],
} as const;

export const Icon = defineComponent({
  name: 'Icon',
  inheritAttrs: false,
  props: {
    name: { type: String as PropType<IconName>, required: true },
    size: { type: [Number, String], default: 18 },
  },
  setup: (props, { attrs }) => () => h('svg', {
    ...attrs,
    xmlns: 'http://www.w3.org/2000/svg',
    width: props.size, height: props.size, viewBox: '0 0 24 24',
    fill: 'none', stroke: 'currentColor',
    'stroke-width': 1.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
    class: ['icon', attrs.class],
    // An icon beside its own label is decoration and must not be read twice; one that stands
    // alone carries the label and is not hidden.
    'aria-hidden': attrs['aria-label'] ? undefined : 'true',
    focusable: 'false',
  }, paths[props.name].map(d => h('path', { d }))),
});

function icon(name: IconName) {
  return defineComponent({
    name,
    inheritAttrs: false,
    props: { size: { type: [Number, String], default: 18 } },
    setup: (props, { attrs }) => () => h(Icon, { ...attrs, size: props.size, name }),
  });
}

export const Archive = icon('Archive'), ArrowDown = icon('ArrowDown'), ArrowLeft = icon('ArrowLeft');
export const ArrowUp = icon('ArrowUp'), ArrowUpDown = icon('ArrowUpDown'), ArrowUpRight = icon('ArrowUpRight');
export const BookOpen = icon('BookOpen'), Bookmark = icon('Bookmark'), Check = icon('Check');
export const ChevronDown = icon('ChevronDown'), ChevronLeft = icon('ChevronLeft'), ChevronRight = icon('ChevronRight');
export const CircleHelp = icon('CircleHelp'), Columns = icon('Columns'), Copy = icon('Copy');
export const Database = icon('Database'), Download = icon('Download'), ExternalLink = icon('ExternalLink');
export const FileCheck = icon('FileCheck'), FileSpreadsheet = icon('FileSpreadsheet'), FileText = icon('FileText');
export const FlaskConical = icon('FlaskConical'), FolderOpen = icon('FolderOpen'), History = icon('History');
export const List = icon('List'), LoaderCircle = icon('LoaderCircle'), Moon = icon('Moon');
export const MoreHorizontal = icon('MoreHorizontal'), PanelLeftClose = icon('PanelLeftClose');
export const PanelLeftOpen = icon('PanelLeftOpen'), PanelRight = icon('PanelRight'), Paperclip = icon('Paperclip');
export const Pause = icon('Pause'), Pencil = icon('Pencil'), Play = icon('Play'), Plus = icon('Plus');
export const RotateCcw = icon('RotateCcw'), Save = icon('Save'), Search = icon('Search');
export const MessageSquare = icon('MessageSquare'), Trash = icon('Trash');
export const Settings = icon('Settings'), Shuffle = icon('Shuffle'), SlidersHorizontal = icon('SlidersHorizontal');
export const Square = icon('Square'), Sun = icon('Sun'), Upload = icon('Upload'), Waves = icon('Waves');
export const X = icon('X');

/* The old set spelled three of these with the trailing digit Lucide uses to distinguish a
   second drawing of the same idea. There is only one drawing here, so these are aliases
   rather than three near-identical icons nobody can tell apart. */
export const Columns3 = Columns, FileCheck2 = FileCheck, Settings2 = Settings;
