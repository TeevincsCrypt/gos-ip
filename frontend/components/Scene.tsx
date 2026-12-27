import Image from "next/image";
import harbour from "@/public/harbour.jpg";
import lighthouse from "@/public/lighthouse.jpg";

/** A view of the harbour, rendered for this app. Its sky matches the page colour, so text can sit on it. */
export function Scene({ view = "harbour", position = "object-bottom", priority }: { view?: "harbour" | "lighthouse"; position?: string; priority?: boolean }) {
  return <Image src={view === "harbour" ? harbour : lighthouse} alt="" fill preload={priority} quality={85} sizes="max(100vw, 160vh)" className={`-z-10 object-cover ${position}`} />;
}
