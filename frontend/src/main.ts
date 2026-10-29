import './styles/main.css';
import { applyTheme } from './core/theme';
import { mountApp } from './app';

applyTheme(); // before mounting, so the first paint is already in the saved theme
mountApp(document.querySelector<HTMLDivElement>('#app')!);
