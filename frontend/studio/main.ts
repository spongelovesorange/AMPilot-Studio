import { createApp } from 'vue';
import App from './components/WorkspaceRoot.vue';
import './styles/tokens.css';
import './styles/styles.css';
import './styles/pilot-ui.css';
import './styles/controls.css';
import './styles/pilot-interface.css';
import './styles/workbench-polish.css';
import './styles/account.css';
import './styles/typography.css';
// Public conversation routes bypass SessionGate, so restore the theme before any view mounts.
try { document.documentElement.dataset.theme = localStorage.getItem('ampilot.theme') === 'dark' ? 'dark' : 'light'; }
catch { document.documentElement.dataset.theme = 'light'; }
createApp(App).mount('#app');
