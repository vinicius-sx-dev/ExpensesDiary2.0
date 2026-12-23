import tseslint from "typescript-eslint";
export default [
  { ignores: ["src/lib/generated/**", "dist*/**", "node_modules/**", ".expo/**"] },
  ...tseslint.configs.recommended,
  { files: ["src/components/Photo.tsx", "App.tsx"], rules: { "@typescript-eslint/no-require-imports": ["error",{allow: ["^(\\.\\./\\.\\./|\\./)assets/(photos|fonts)/[A-Za-z-]+\\.(webp|ttf)$"]}] } },
];
