import { type MouseEvent, type ReactNode, useEffect, useState } from "react";

// Tiny History-API router: four routes do not justify a routing dependency.
export type Route =
  | { name: "repositories" }
  | { name: "pulls"; repoId: string }
  | { name: "pull"; prId: string }
  | { name: "run"; runId: string }
  | { name: "notFound" };

const ID = "([0-9a-fA-F-]{36})";

export function parse(pathname: string): Route {
  let match: RegExpMatchArray | null;
  if (pathname === "/" || pathname === "") return { name: "repositories" };
  if ((match = pathname.match(new RegExp(`^/repos/${ID}$`)))) return { name: "pulls", repoId: match[1] };
  if ((match = pathname.match(new RegExp(`^/pulls/${ID}$`)))) return { name: "pull", prId: match[1] };
  if ((match = pathname.match(new RegExp(`^/runs/${ID}$`)))) return { name: "run", runId: match[1] };
  return { name: "notFound" };
}

export function navigate(path: string) {
  window.history.pushState(null, "", path);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(window.location.pathname));
  useEffect(() => {
    const update = () => setRoute(parse(window.location.pathname));
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);
  return route;
}

export function Link({ to, children, className }: { to: string; children: ReactNode; className?: string }) {
  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    navigate(to);
  };
  return (
    <a href={to} onClick={onClick} className={className}>
      {children}
    </a>
  );
}
