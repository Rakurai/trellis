import { type UIEvent, useEffect, useRef } from "react";

/**
 * A scroll view that follows its newest content while the reader is at the bottom, and leaves the reader alone after
 * they scroll up. `content` wraps what grows (cards, images as they load, messages).
 */
export function usePinnedBottom() {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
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
    pinned.current = view.scrollHeight - view.scrollTop - view.clientHeight < 24;
  };
  return { scroller, content, onScroll };
}
