import Link from "next/link";
import { ManualJobForm } from "@/components/ManualJobForm";

export default function NewJobPage() {
  return (
    <section className="max-w-3xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Add a job</h1>
        <p className="mt-1 text-sm text-fg-muted">
          Found a job JobRadar didn&apos;t show you, like a recruiter DM or a LinkedIn post? Paste it here. It&apos;s scored like any other
          job, and the job page explains why the crawl missed it and how to catch jobs like it next time. On a computer, the{" "}
          <Link className="text-accent underline" href="/settings#capture">Add to JobRadar button</Link> fills this in from the page you&apos;re viewing.
        </p>
      </div>
      <ManualJobForm />
    </section>
  );
}
