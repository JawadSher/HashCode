import { isValidElement, type ReactElement, type ReactNode } from "react";

export type InspectableProps = {
  id?: string;
  children?: ReactNode;
  [key: string]: unknown;
};

export type InspectableElement = ReactElement<InspectableProps>;

export function requireElement(node: ReactNode): InspectableElement {
  if (!isValidElement(node)) {
    throw new Error("expected a React element");
  }
  return node as InspectableElement;
}

export function expandElement(node: ReactNode): ReactNode {
  if (!isValidElement(node)) return node;
  const element = node as InspectableElement;
  if (typeof element.type === "function") {
    return (element.type as (props: InspectableProps) => ReactNode)(
      element.props,
    );
  }
  return element;
}

export function collectText(node: ReactNode): string {
  const expanded = expandElement(node);
  if (expanded !== node) return collectText(expanded);
  if (node === null || node === undefined || typeof node === "boolean") {
    return "";
  }
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) return node.map(collectText).join("");
  if (isValidElement(node)) {
    return collectText((node.props as InspectableProps).children);
  }
  return "";
}

export function findById(
  node: ReactNode,
  id: string,
): InspectableElement | undefined {
  const expanded = expandElement(node);
  if (expanded !== node) return findById(expanded, id);
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = findById(child, id);
      if (found) return found;
    }
    return undefined;
  }
  if (!isValidElement(node)) return undefined;
  const element = node as InspectableElement;
  if (element.props.id === id) return element;
  return findById(element.props.children, id);
}

export function findAll(
  node: ReactNode,
  predicate: (element: InspectableElement) => boolean,
): InspectableElement[] {
  const expanded = expandElement(node);
  if (expanded !== node) return findAll(expanded, predicate);
  if (Array.isArray(node)) {
    return node.flatMap((child) => findAll(child, predicate));
  }
  if (!isValidElement(node)) return [];
  const element = node as InspectableElement;
  const matches = predicate(element) ? [element] : [];
  return matches.concat(findAll(element.props.children, predicate));
}
