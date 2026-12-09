import { createElement, useLayoutEffect, useRef, type ComponentRef, type ReactNode, type RefObject } from "react";
import { Platform, type View } from "react-native";
import { Modal } from "@getpaseo/plugin/client/ui";

// React Native Web can place display:contents wrappers between a field and its flex row.
function DesktopTeamRow() {
  const anchor = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const row = anchor.current?.closest<HTMLElement>('[data-testid="new-workspace-ref-picker-row"]');
    if (!row) return;
    let field: HTMLElement | null = null;
    for (let node = anchor.current?.parentElement; node && node !== row; node = node.parentElement) {
      if (getComputedStyle(node).display !== "contents") field = node;
    }
    if (!field) return;
    const previous: Array<() => void> = [];
    function set(element: HTMLElement, property: string, value: string) {
      const old = element.style.getPropertyValue(property);
      const priority = element.style.getPropertyPriority(property);
      element.style.setProperty(property, value, "important");
      previous.push(() => element.style.setProperty(property, old, priority));
    }
    set(row, "flex-wrap", "wrap");
    set(field, "order", "-1");
    set(field, "width", "100%");
    set(field, "min-width", "0");
    set(field, "flex-shrink", "0");
    return () => { for (const restore of previous) restore(); };
  }, []);
  return createElement("span", {ref:anchor, hidden:true});
}

export function TeamRowLayout() {
  return Platform.OS === "web" ? createElement(DesktopTeamRow) : null;
}


type DropdownProps = {
  title:string;
  anchor: RefObject<ComponentRef<typeof View> | null>;
  onClose: () => void;
  children: ReactNode;
};

const SEARCH_STYLE = `
[data-robots-lead-dropdown] [data-testid="robots-lead-search"],
[data-robots-lead-dropdown] [data-testid="robots-lead-search"]:focus,
[data-robots-lead-dropdown] [data-testid="robots-lead-search"]:focus-visible {
  outline: none !important;
  box-shadow: none !important;
  border: none !important;
}`;

function DesktopRoleDropdown({anchor, onClose, children, title}: DropdownProps) {
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useLayoutEffect(() => { close.current = onClose; }, [onClose]);
  useLayoutEffect(() => {
    const layer = panel.current;
    const button = anchor.current as unknown as HTMLElement | null;
    if (!layer || !button) return;
    function position() {
      if (!layer || !button) return;
      const rect = button.getBoundingClientRect();
      if (!rect.width || !button.isConnected) { close.current(); return; }
      const width = Math.min(Math.max(rect.width, 320), 380, window.innerWidth - 24);
      layer.style.width = `${width}px`;
      const height = layer.getBoundingClientRect().height;
      const below = window.innerHeight - rect.bottom - 8;
      const above = rect.top - 8;
      const top = below >= height || below >= above ? rect.bottom + 6 : rect.top - height - 6;
      layer.style.left = `${Math.max(12, Math.min(rect.right - width, window.innerWidth - width - 12))}px`;
      layer.style.top = `${Math.max(12, Math.min(top, window.innerHeight - height - 12))}px`;
    }
    function dismiss(event: PointerEvent) {
      const target = event.target as Node | null;
      if (target && !layer?.contains(target) && !button?.contains(target)) close.current();
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      close.current();
      button?.focus();
    }
    // The browser top layer escapes SettingsCard clipping without importing host internals.
    layer.showPopover();
    position();
    layer.querySelector<HTMLInputElement>('[data-testid="robots-lead-search"]')?.focus();
    const observer = new ResizeObserver(position);
    observer.observe(layer);
    observer.observe(button);
    window.addEventListener("resize", position);
    document.addEventListener("scroll", position, true);
    document.addEventListener("pointerdown", dismiss, true);
    document.addEventListener("keydown", escape, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", position);
      document.removeEventListener("scroll", position, true);
      document.removeEventListener("pointerdown", dismiss, true);
      document.removeEventListener("keydown", escape, true);
      layer.hidePopover();
    };
  }, [anchor]);
  return createElement("div", {
    ref:panel, popover:"manual", role:"dialog", "aria-label":title, "data-robots-lead-dropdown":"",
    style:{position:"fixed", inset:"auto", margin:0, padding:0, border:0, background:"transparent",
      maxWidth:"none", maxHeight:"calc(100dvh - 24px)", overflow:"auto", borderRadius:10,
      boxShadow:"0 8px 28px rgba(0,0,0,0.28)"},
  }, createElement("style", null, SEARCH_STYLE), children);
}

export function RoleDropdown(props: DropdownProps) {
  if (Platform.OS === "web") return createElement(DesktopRoleDropdown, props);
  return createElement(Modal, {title:props.title, open:true, onOpenChange:open => {if (!open) props.onClose();},
    children:createElement(Modal.Content, {scrollable:false, contentContainerStyle:{padding:0, gap:0}, children:props.children})});
}
