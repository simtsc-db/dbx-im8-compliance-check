import { useListCatalogVersionsSuspense } from "@/lib/api";
import selector from "@/lib/selector";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

interface VersionSelectorProps {
  catalogVersion: string | undefined;
  onChange: (version: string | undefined) => void;
}

export function VersionSelector({ catalogVersion, onChange }: VersionSelectorProps) {
  const { data: versions } = useListCatalogVersionsSuspense(selector());

  const selectedValue = catalogVersion ?? "latest";

  return (
    <Select
      value={selectedValue}
      onValueChange={(val) => {
        onChange(val === "latest" ? undefined : val);
      }}
    >
      <SelectTrigger className="w-[260px] bg-white/10 border-white/30 text-white text-xs h-8">
        <SelectValue placeholder="Select IM8 version" />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="latest">
          <span className="font-semibold">Latest</span>
          {versions.length > 0 && (
            <span className="text-muted-foreground ml-1.5">
              (v{versions[0].catalog_version})
            </span>
          )}
        </SelectItem>
        {versions.map((v) => (
          <SelectItem key={v.catalog_version} value={v.catalog_version}>
            <span>IM8 Reform v{v.catalog_version}</span>
            <span className="text-muted-foreground ml-1.5 text-[10px]">
              {v.control_count} controls
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
