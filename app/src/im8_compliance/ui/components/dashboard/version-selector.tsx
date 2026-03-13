import { useListVersionsSuspense } from "@/lib/api";
import selector from "@/lib/selector";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

interface VersionSelectorProps {
  versionId: number | undefined;
  onChange: (id: number | undefined) => void;
}

export function VersionSelector({ versionId, onChange }: VersionSelectorProps) {
  const { data: versions } = useListVersionsSuspense(selector());

  const current = versions.find((v) => v.is_current);
  const selectedValue = versionId !== undefined ? String(versionId) : "current";

  return (
    <Select
      value={selectedValue}
      onValueChange={(val) => {
        if (val === "current") {
          onChange(undefined);
        } else {
          onChange(Number(val));
        }
      }}
    >
      <SelectTrigger className="w-[220px] bg-white/10 border-white/30 text-white text-xs h-8">
        <SelectValue placeholder="Select version" />
      </SelectTrigger>
      <SelectContent>
        {current && (
          <SelectItem value="current">
            <span className="font-semibold">{current.version_label}</span>
            <span className="text-muted-foreground ml-1.5">(current)</span>
          </SelectItem>
        )}
        {versions
          .filter((v) => !v.is_current)
          .map((v) => (
            <SelectItem key={v.id} value={String(v.id)}>
              <span>{v.version_label}</span>
              <span className="text-muted-foreground ml-1.5 text-[10px]">
                {new Date(v.created_at).toLocaleDateString()}
              </span>
            </SelectItem>
          ))}
      </SelectContent>
    </Select>
  );
}
