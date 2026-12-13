import { useEffect, useState } from "react";
import { api, type Recipe, type RecipeDetail } from "./api";
import { DiffView } from "./DiffView";
import { dateTime } from "./format";
import { Instructions } from "./Instructions";

function RecipeChange({ version }: Readonly<{ version: number }>) {
  const [detail, setDetail] = useState<RecipeDetail | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api
      .recipe(version)
      .then(setDetail)
      .catch(() => {
        setFailed(true);
      });
  }, [version]);

  if (failed)
    return (
      <p className="error">
        Recipe version {version} didn&apos;t load. Refresh the page to try
        again.
      </p>
    );
  if (!detail)
    return <p className="muted">Loading recipe version {version}.</p>;
  if (version === 1) return <Instructions text={detail.text} />;
  return (
    <>
      <p>{detail.reason}</p>
      <DiffView
        lines={detail.diff}
        label={`Changes in recipe version ${String(version)}`}
      />
    </>
  );
}

export function RecipeVersions({ recipes }: Readonly<{ recipes: Recipe[] }>) {
  const [shown, setShown] = useState<number | null>(null);
  return (
    <>
      <div className="table-wrap">
        <table aria-label="Recipe versions">
          <thead>
            <tr>
              <th>Version</th>
              <th>Approved by</th>
              <th>Reason</th>
              <th>
                <span className="sr-only">Changes</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {recipes.map((recipe) => (
              <tr key={recipe.version}>
                <td className="figure">{recipe.version}</td>
                <td>
                  {recipe.approved_by_name && recipe.approved_at
                    ? `${recipe.approved_by_name}, ${dateTime(recipe.approved_at)}`
                    : recipe.proposed_by}
                </td>
                <td>{recipe.reason}</td>
                <td className="num">
                  <button
                    type="button"
                    onClick={() => {
                      setShown(recipe.version);
                    }}
                  >
                    {recipe.version === 1 ? "Show recipe" : "Show changes"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown !== null && <RecipeChange key={shown} version={shown} />}
    </>
  );
}
