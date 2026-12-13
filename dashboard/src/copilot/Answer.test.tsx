import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Answer } from "./Answer";

afterEach(cleanup);

it("shows tables, lists and bold text", () => {
  render(
    <Answer
      text={
        "**Two** claims:\n\n- One\n- Two\n\n| A | B |\n|---|---|\n| 1 | 2 |"
      }
    />,
  );
  expect(screen.getByText("Two", { selector: "strong" })).toBeDefined();
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getAllByRole("cell").map((c) => c.textContent)).toEqual([
    "1",
    "2",
  ]);
});

it("links each claim's id to its page, however it's written", () => {
  render(
    <Answer
      text={
        "CLM-1001, **CLM-1002**, `CLM-1003`, [CLM-1004](#/claims/CLM-1004) and E7-CLM-1005."
      }
    />,
  );
  const links = screen.getAllByRole("link");
  expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
    ["CLM-1001", "#/claims/CLM-1001"],
    ["CLM-1002", "#/claims/CLM-1002"],
    ["CLM-1003", "#/claims/CLM-1003"],
    ["CLM-1004", "#/claims/CLM-1004"],
    ["E7-CLM-1005", "#/claims/E7-CLM-1005"],
  ]);
});

it("leaves code that isn't only an id as it is", () => {
  render(<Answer text={"Use `get_claim CLM-1001`."} />);
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.getByText("get_claim CLM-1001")).toBeDefined();
});

it("shows no image, raw HTML or outside link", () => {
  const { container } = render(
    <Answer
      text={
        '![a](https://x.example/a.png) <b onclick="x()">raw</b> [a site](https://x.example) https://y.example <script>bad()</script>'
      }
    />,
  );
  expect(container.querySelector("img, b, script, a")).toBeNull();
  expect(container.textContent).toContain("a site");
  expect(container.innerHTML).not.toContain("x.example");
});
