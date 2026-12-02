import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { applyTheme, getStoredTheme } from './lib/theme';
import './styles/pmo-prototype.css';
import './styles/tokens-v2.css';
import './styles/import-v2.css';
import './styles/topbar-v2.css';
import './styles/fx-v2.css';
import './styles/mac-v3.css';
import './styles/versions-v2.css';
import './styles/convert-v1.css';

document.documentElement.classList.add('lite');
const theme = getStoredTheme();
if (theme) applyTheme(theme);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
