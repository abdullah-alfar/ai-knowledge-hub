import { expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Sources } from "./Sources";
it("opens an accessible citation sheet with the original snapshot", async () => {
  render(
    <Sources
      sources={[
        {
          source_id: 1,
          document_id: "owned",
          chunk_id: "chunk-a",
          filename: "policy.txt",
          page_number: 2,
          similarity: 0.83,
          source_text: "Employees receive 24 days of leave.",
        },
      ]}
    />,
  );
  await userEvent.click(screen.getByRole("button"));
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByText("Employees receive 24 days of leave.")).toBeTruthy();
  expect(screen.getByText("chunk-a")).toBeTruthy();
  expect(screen.getByText("0.83")).toBeTruthy();
  expect(
    screen.getByText("No metadata in this saved source snapshot."),
  ).toBeTruthy();
});
