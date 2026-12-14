import { api, type Recipe, type RecipeDetail } from "./api";
import { DiffView } from "./DiffView";
import { dateTime } from "./format";
import { Instructions } from "./Instructions";
import { ShowDetail } from "./ShowDetail";
import { useDetail } from "./useDetail";

function RecipeChange({ detail }: Readonly<{ detail: RecipeDetail }>) {
  if (detail.version === 1) return <Instructions text={detail.text} />;
  return (
    <>
      <p>{detail.reason}</p>
      <DiffView
        lines={detail.diff}
        label={`Changes in recipe version ${String(detail.version)}`}
      />
    </>
  );
}

export function RecipeVersions({ recipes }: Readonly<{ recipes: Recipe[] }>) {
  const { detail, busy, failed, panel, show } = useDetail(api.recipe);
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
                  <ShowDetail
                    version={recipe.version}
                    busy={busy}
                    failed={failed}
                    onShow={show}
                  >
                    {recipe.version === 1 ? "Show recipe" : "Show changes"}
                  </ShowDetail>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {detail && (
        <div className="detail" ref={panel}>
          <RecipeChange detail={detail} />
        </div>
      )}
    </>
  );
}
