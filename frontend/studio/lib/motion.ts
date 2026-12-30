/* Motion preference: the reader's, then the system's.
 *
 * This survived the redesign because it is not decoration -- it honours
 * prefers-reduced-motion, remembers an explicit choice, and pauses work when the tab is
 * hidden. What did not survive is the click-sparkle directive that shared the file: specks
 * thrown from every button is the opposite of a quiet research surface, and it answered no
 * question a researcher was asking.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { effectiveMotion, type MotionPreference } from './pilot-state';

function saved(): MotionPreference {
  try {
    const value = localStorage.getItem('ampilot.motion');
    return value === 'off' || value === 'gentle' ? value : 'full';
  } catch { return 'full'; }
}

const preference = ref<MotionPreference>(saved());
const media = window.matchMedia('(prefers-reduced-motion: reduce)');
const reduced = ref(media.matches);
const motion = computed(() => effectiveMotion(preference.value, reduced.value));

let users = 0;
const updateMedia = () => { reduced.value = media.matches; };
const visibility = () => { document.documentElement.dataset.pilotPaused = String(document.hidden); };
watch(motion, value => { document.documentElement.dataset.pilotMotion = value; }, { immediate: true });

export function useMotion() {
  onMounted(() => {
    if (users++ === 0) {
      media.addEventListener('change', updateMedia);
      document.addEventListener('visibilitychange', visibility);
      updateMedia(); visibility();
    }
  });
  onBeforeUnmount(() => {
    if (--users === 0) {
      media.removeEventListener('change', updateMedia);
      document.removeEventListener('visibilitychange', visibility);
    }
  });
  function setMotion(value: MotionPreference) {
    preference.value = value;
    try { localStorage.setItem('ampilot.motion', value); } catch { /* Still works for this session. */ }
  }
  return { preference, motion, reduced, setMotion };
}
