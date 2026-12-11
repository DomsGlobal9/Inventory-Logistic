// One small floating panel at a time, under (or above) what opened it. Lives in the open popup when there is one,
// because a <dialog> covers everything outside it.
let current: { close: () => void; anchor: HTMLElement } | null = null;

export const closePopover = () => current?.close();
export const isOpenFor = (anchor: HTMLElement) => current?.anchor === anchor;

export function openPopover(anchor: HTMLElement, content: HTMLElement, onClose?: () => void): void {
  closePopover();
  const host = anchor.closest('dialog') ?? document.body;
  content.classList.add('popover');
  host.append(content);
  const place = () => {
    const a = anchor.getBoundingClientRect();
    content.style.minWidth = `${a.width}px`;
    const height = content.offsetHeight;
    const below = innerHeight - a.bottom - 8;
    const top = below >= height || below >= a.top ? a.bottom + 4 : a.top - height - 4;
    content.style.maxHeight = `${Math.max(160, (top > a.top ? below : a.top) - 12)}px`;
    content.style.top = `${Math.max(8, top)}px`;
    content.style.left = `${Math.max(8, Math.min(a.left, innerWidth - content.offsetWidth - 8))}px`;
  };
  place();
  const outside = (e: Event) => {
    if (!content.contains(e.target as Node) && !anchor.contains(e.target as Node)) close();
  };
  const key = (e: KeyboardEvent) => {
    if (e.key !== 'Escape') return;
    e.preventDefault(); // close this, not the popup behind it
    e.stopPropagation();
    close();
    anchor.focus();
  };
  const scrolled = (e: Event) => !content.contains(e.target as Node) && close();
  const close = () => {
    content.remove();
    document.removeEventListener('pointerdown', outside, true);
    document.removeEventListener('keydown', key, true);
    document.removeEventListener('scroll', scrolled, true);
    window.removeEventListener('resize', close);
    current = null;
    onClose?.();
  };
  document.addEventListener('pointerdown', outside, true);
  document.addEventListener('keydown', key, true);
  document.addEventListener('scroll', scrolled, true);
  window.addEventListener('resize', close);
  current = { close, anchor };
}
