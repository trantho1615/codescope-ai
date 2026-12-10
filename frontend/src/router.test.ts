import { parse } from "./router";

const id = "0f8fad5b-d9cb-469f-a165-70867728950e";

describe("router", () => {
  it("parses known routes and rejects others", () => {
    expect(parse("/")).toEqual({ name: "repositories" });
    expect(parse(`/runs/${id}`)).toEqual({ name: "run", runId: id });
    expect(parse(`/pulls/${id}`)).toEqual({ name: "pull", prId: id });
    expect(parse(`/repos/${id}`)).toEqual({ name: "pulls", repoId: id });
    expect(parse("/runs/../../etc")).toEqual({ name: "notFound" });
  });
});
