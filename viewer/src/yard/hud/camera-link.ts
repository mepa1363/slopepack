// Synced cameras for Compare (UI guide §5.15): one pose, shared by every view. Whoever the user is
// moving leads; the others copy its pose. A view that is updated because of a copy does not lead, so
// two views cannot ping-pong. Pure: the scene code calls `moved` from its controls and `onPose` applies it.
export interface Pose { position: [number, number, number]; target: [number, number, number] }

export class CameraLink {
  private pose: Pose | null = null;
  private applying = false;
  private readonly views = new Map<string, (pose: Pose) => void>();

  /** Register a view; it is given the current pose at once, if there is one. */
  add(id: string, onPose: (pose: Pose) => void): () => void {
    this.views.set(id, onPose);
    if (this.pose) onPose(this.pose);
    return () => { this.views.delete(id); };
  }

  /** A view moved (the user did it). Every other view gets the same pose. */
  moved(id: string, pose: Pose): void {
    if (this.applying) return; // a copy, not the user
    this.pose = { position: [...pose.position], target: [...pose.target] };
    this.applying = true;
    try {
      for (const [other, apply] of this.views) if (other !== id) apply(this.pose);
    } finally {
      this.applying = false;
    }
  }

  get current(): Pose | null { return this.pose; }
}
