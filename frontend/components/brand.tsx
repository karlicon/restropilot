import { ScanLine } from "lucide-react";
import Link from "next/link";

export function Brand({ link = true }: { link?: boolean }) {
  const content = (
    <>
      <span className="brand-icon">
        <ScanLine size={19} strokeWidth={2.6} />
      </span>
      <span className="brand-word">
        DinePilot<span> AI</span>
      </span>
    </>
  );
  return link ? (
    <Link className="brand" href="/">
      {content}
    </Link>
  ) : (
    <div className="brand">{content}</div>
  );
}
