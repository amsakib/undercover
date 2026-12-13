/** What this needs of a piece of parsed markdown. */
interface Piece {
  type: string;
  value?: string;
  url?: string;
  children?: Piece[];
}

const CLAIM_IDS = /((?:E\d+-)?CLM-\d+)/;

function linkTo(claimId: string, piece: Piece): Piece {
  return {
    type: "link",
    url: `#/claims/${claimId}`,
    children: [{ ...piece, value: claimId }],
  };
}

/** A piece of text with each claim's id as a link to its page. Code is linked only
 * when it's an id and nothing else. */
function withLinks(piece: Piece): Piece[] {
  const parts = (piece.value ?? "").split(CLAIM_IDS);
  const alone = parts.length === 3 && parts[0] === "" && parts[2] === "";
  if (piece.type === "inlineCode" && !alone) return [piece];
  return parts
    .map((value, i) => (i % 2 ? linkTo(value, piece) : { type: "text", value }))
    .filter((part) => part.type === "link" || part.value !== "");
}

function linkClaims(piece: Piece) {
  if (piece.type === "link") return;
  piece.children = piece.children?.flatMap((child) => {
    if (child.type === "text" || child.type === "inlineCode")
      return withLinks(child);
    linkClaims(child);
    return [child];
  });
}

/** A remark plugin that links each claim's id to its page. */
export function remarkClaimLinks() {
  return linkClaims;
}
