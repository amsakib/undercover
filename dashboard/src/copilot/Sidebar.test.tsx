import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as auth from "../auth";
import { DANA, MARCUS, mockApi, type Routes } from "../testApi";
import { openConversation, rememberConversation } from "./remembered";
import { Sidebar } from "./Sidebar";
import { conversation, ID, step, turn } from "./testTurns";

vi.mock("../auth", () => ({
  accessToken: vi.fn(() => Promise.resolve("token")),
  longAccessToken: vi.fn(() => Promise.resolve("renewed")),
}));

const READ = `GET /api/conversations/${ID}`;
const CARD = {
  step_id: 7,
  claim_id: "CLM-1012",
  customer: "Lena Hoffmann",
  amount: 1250,
  reason: "The stay is covered.",
};
const WAITING = turn({
  status: "waiting",
  answer: null,
  confirmation: CARD,
  steps: [step({ step_id: 7, status: "waiting", result: null })],
});

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

async function pass(milliseconds = 0) {
  await act(() => vi.advanceTimersByTimeAsync(milliseconds));
}

/** Show the sidebar with a conversation already open, or none. */
async function shown(routes: Routes, opened: string | null = ID) {
  const fetched = mockApi(routes);
  rememberConversation(DANA.handler_id, opened);
  const collapse = vi.fn();
  render(<Sidebar handler={DANA} onClose={collapse} />);
  await pass();
  const calls = (key: string) =>
    fetched.mock.calls.filter(
      ([path, init]) => `${init?.method ?? "GET"} ${path}` === key,
    );
  return { fetched, collapse, calls };
}

function box() {
  return screen.getByRole<HTMLTextAreaElement>("textbox", {
    name: "Ask the Copilot",
  });
}

function type(text: string) {
  fireEvent.change(box(), { target: { value: text } });
}

it("greets the handler by first name with questions to click", async () => {
  const routes: Routes = {
    "POST /api/conversations/start": { conversation_id: ID, turn_id: 1 },
    [READ]: conversation(turn()),
  };
  const { calls } = await shown(routes, null);
  expect(screen.getByText("Hello Dana")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "What needs me today?" }));
  expect(screen.getByRole("status").textContent).toContain("Working");
  await pass();
  expect(screen.getByText("Nothing does.")).toBeDefined();
  const [[, init]] = calls("POST /api/conversations/start");
  expect(init?.body).toBe('{"message":"What needs me today?"}');
  expect(init?.headers).toMatchObject({ Authorization: "Bearer renewed" });
  expect(openConversation(DANA.handler_id)).toBe(ID);
  expect(openConversation(MARCUS.handler_id)).toBeNull();
});

it("sends on Enter, and starts a new line on Shift+Enter", async () => {
  const path = `POST /api/conversations/${ID}/messages`;
  const { calls } = await shown({
    [READ]: conversation(turn()),
    [path]: { conversation_id: ID, turn_id: 2 },
  });
  type("And tomorrow?  ");
  fireEvent.keyDown(box(), { key: "Enter", shiftKey: true });
  fireEvent.keyDown(box(), { key: "Enter", isComposing: true });
  expect(calls(path)).toHaveLength(0);
  fireEvent.keyDown(box(), { key: "Enter" });
  await pass();
  expect(calls(path)[0][1]?.body).toBe('{"message":"And tomorrow?"}');
  expect(box().value).toBe("");
});

it("sends nothing from an empty box", async () => {
  const { calls } = await shown({}, null);
  type("   ");
  fireEvent.keyDown(box(), { key: "Enter" });
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Send" }).disabled,
  ).toBe(true);
  await pass();
  expect(calls("POST /api/conversations/start")).toHaveLength(0);
});

it("reads each second while a turn works, then stops", async () => {
  const routes: Routes = {
    [READ]: conversation(
      turn({
        status: "working",
        answer: null,
        steps: [step({ status: "working", result: null, seconds: null })],
      }),
    ),
  };
  const { calls } = await shown(routes);
  expect(box().disabled).toBe(true);
  expect(box().placeholder).toBe("The Copilot is working");
  expect(screen.queryByRole("status")).toBeNull();
  const before = calls(READ).length;
  await pass(3000);
  expect(calls(READ)).toHaveLength(before + 3);

  routes[READ] = conversation(
    turn({ status: "working", answer: null, steps: [step()] }),
  );
  await pass(1000);
  expect(screen.getByRole("status").textContent).toContain("Working");

  routes[READ] = conversation(turn({ steps: [step()] }));
  await pass(1000);
  expect(screen.getByText(/3 model calls/).textContent).toBe(
    "3 model calls · under $0.01 · 12s",
  );
  expect(box().disabled).toBe(false);
  const after = calls(READ).length;
  await pass(10_000);
  expect(calls(READ)).toHaveLength(after);
});

it("asks for the confirmation first, and never reads while it waits", async () => {
  const path = `POST /api/conversations/${ID}/confirmation`;
  const routes: Routes = {
    [READ]: conversation(WAITING),
    [path]: { conversation_id: ID, turn_id: 1 },
  };
  const { calls } = await shown(routes);
  const card = screen.getByRole("region", { name: "Confirm the sign-off" });
  for (const text of ["CLM-1012", "Lena Hoffmann", "$1,250.00", CARD.reason])
    expect(card.textContent).toContain(text);
  expect(box().disabled).toBe(true);
  expect(box().placeholder).toBe("Please answer the confirmation first");
  const before = calls(READ).length;
  await pass(10_000);
  expect(calls(READ)).toHaveLength(before);

  routes[READ] = conversation(turn({ answer: "It's paid." }));
  fireEvent.click(screen.getByRole("button", { name: "Sign off and pay" }));
  expect(screen.getByRole("button", { name: "Signing off" })).toBeDefined();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Cancel" }).disabled,
  ).toBe(true);
  await pass();
  const [[, init]] = calls(path);
  expect(init?.body).toBe('{"step_id":7,"confirmed":true}');
  expect(init?.headers).toMatchObject({ Authorization: "Bearer renewed" });
  expect(screen.getByText("It's paid.")).toBeDefined();
});

it("keeps the card when the answer doesn't go through", async () => {
  await shown({ [READ]: conversation(WAITING) });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("button", { name: "Canceling" })).toBeDefined();
  expect(
    screen.getByRole("button", { name: "Sign off and pay" }),
  ).toHaveProperty("disabled", true);
  await pass();
  expect(screen.getByRole("alert").textContent).toMatch(
    /^Your answer didn't go through: .*404/,
  );
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Cancel" }).disabled,
  ).toBe(false);
});

it.each([
  ["failed", "The model is over its rate limit.", "This didn't work."],
  ["stopped", "It was still working after 20 minutes.", "Stopped."],
] as const)(
  "says a turn %s, and the box works again",
  async (status, reason, title) => {
    await shown({
      [READ]: conversation(turn({ status, answer: null, reason })),
    });
    expect(screen.getByText(title)).toBeDefined();
    expect(screen.getByText(new RegExp(reason))).toBeDefined();
    expect(
      screen.getByText("You can carry on with a new message."),
    ).toBeDefined();
    expect(box().disabled).toBe(false);
  },
);

it("keeps a message that wasn't sent, saying why", async () => {
  await shown({}, null);
  vi.mocked(auth.longAccessToken).mockRejectedValueOnce(
    new Error("Invalid refresh token"),
  );
  type("What needs me?");
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(screen.getByRole("button", { name: "Sending" })).toBeDefined();
  await pass();
  expect(screen.getByRole("alert").textContent).toBe(
    "Your message wasn't sent: Invalid refresh token",
  );
  expect(box().value).toBe("What needs me?");
});

it("lists earlier conversations, and starts a new one", async () => {
  const rows = [
    { ...conversation(), title: "The newest question" },
    {
      ...conversation(),
      conversation_id: "another",
      title: "The first question",
    },
  ];
  await shown({
    [READ]: conversation(turn()),
    "GET /api/conversations": rows,
    "GET /api/conversations/another": {
      ...conversation(turn({ answer: "An older answer." })),
      conversation_id: "another",
    },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Earlier conversations" }),
  );
  await pass();
  const list = screen.getByRole("list", { name: "Earlier conversations" });
  const buttons = [...list.querySelectorAll("button")];
  expect(buttons.map((b) => b.firstChild?.textContent)).toEqual([
    "The newest question",
    "The first question",
  ]);
  fireEvent.click(buttons[1]);
  await pass();
  expect(screen.getByText("An older answer.")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "New conversation" }));
  expect(screen.getByText("Hello Dana")).toBeDefined();
  expect(openConversation(DANA.handler_id)).toBeNull();
});

it.each([
  [{ "GET /api/conversations": [] }, "You have no earlier conversations."],
  [{}, "Your earlier conversations can't be read right now."],
])("says when there's none to list", async (routes, said) => {
  await shown(routes, null);
  fireEvent.click(
    screen.getByRole("button", { name: "Earlier conversations" }),
  );
  await pass();
  expect(screen.getByText(said)).toBeDefined();
});

it("forgets a conversation that isn't there any more", async () => {
  await shown({});
  expect(screen.getByText("Hello Dana")).toBeDefined();
  expect(openConversation(DANA.handler_id)).toBeNull();
});

it("keeps trying while our app doesn't answer", async () => {
  const { fetched } = await shown({ [READ]: conversation(turn()) }, null);
  cleanup();
  fetched.mockRejectedValueOnce(new Error("down"));
  rememberConversation(DANA.handler_id, ID);
  render(<Sidebar handler={DANA} onClose={vi.fn()} />);
  await pass();
  expect(screen.getByText("Loading the conversation.")).toBeDefined();
  await pass(1000);
  expect(screen.getByText("Nothing does.")).toBeDefined();
});
