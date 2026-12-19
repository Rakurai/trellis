import { type UIEvent, useEffect, useRef } from "react";

/**
 * A scroll view that follows its newest content while the reader is at the bottom, and leaves the reader alone after
 * they scroll up. `content` wraps what grows (cards, images as they load, messages).
 */
export function usePinnedBottom() {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const last = useRef(0);
  useEffect(() => {
    const view = scroller.current;
    const inner = content.current;
    if (!view || !inner) return;
    const follow = () => {
      if (pinned.current) view.scrollTop = view.scrollHeight;
    };
    const observer = new ResizeObserver(follow);
    observer.observe(inner);
    follow();
    return () => observer.disconnect();
  }, []);
  const onScroll = (event: UIEvent<HTMLElement>) => {
    const view = event.currentTarget;
    // Content that grows before this event also leaves a gap below, so only a move up counts as leaving the bottom.
    if (view.scrollHeight - view.scrollTop - view.clientHeight < 24) pinned.current = true;
    else if (view.scrollTop < last.current) pinned.current = false;
    last.current = view.scrollTop;
  };
  return { scroller, content, onScroll };
}
