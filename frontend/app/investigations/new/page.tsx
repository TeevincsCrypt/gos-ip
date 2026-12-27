import { NewInvestigationForm } from "@/components/NewInvestigationForm";
import { Shell } from "@/components/Shell";

export const metadata = { title: "New investigation" };
export default function NewInvestigation() {
  return <Shell><NewInvestigationForm /></Shell>;
}
