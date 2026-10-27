/** Docker image references typed into the Source step: "repo", "repo:tag", "host:5000/repo:tag", "repo@sha256:…". */
export interface ImageRef {
  image: string; // registry/repository, without tag or digest
  tag?: string;
  digest?: string;
}

/** A colon counts as a tag only after the last "/" (so a registry port like localhost:5000 is not a tag). */
export function splitImageRef(ref: string): ImageRef {
  const [name, digest] = ref.trim().split('@', 2);
  const colon = name.lastIndexOf(':');
  if (colon > name.lastIndexOf('/')) return { image: name.slice(0, colon), tag: name.slice(colon + 1) || undefined, digest };
  return { image: name, digest };
}

/** The full reference sent to the coordinator: a tag already in the image field wins over the Tag field. */
export function imageReference(image: string, tag: string): string {
  const ref = splitImageRef(image);
  if (ref.digest) return `${ref.image}${ref.tag ? `:${ref.tag}` : ''}@${ref.digest}`;
  return `${ref.image}:${ref.tag || tag.trim() || 'latest'}`;
}
