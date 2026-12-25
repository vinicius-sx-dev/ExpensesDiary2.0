import tseslint from "typescript-eslint";
export default [
  { ignores: ["src/lib/generated/**", "dist*/**", "node_modules/**", ".expo/**"] },
  ...tseslint.configs.recommended,
  { files: ["src/components/Photo.tsx", "src/components/Brand.tsx", "App.tsx"], rules: { "@typescript-eslint/no-require-imports": ["error",{allow: ["^(\\.\\./\\.\\./|\\./)assets/(photos|fonts|icon)/[A-Za-z-]+\\.(webp|ttf|png)$"]}] } },
];
