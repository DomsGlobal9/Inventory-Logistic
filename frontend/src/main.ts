import './styles/main.css';
import { applyTheme } from './core/theme';
import { startApp } from './app';

applyTheme(); // before mounting, so the first paint is already in the saved theme
void startApp(document.querySelector<HTMLDivElement>('#app')!);
