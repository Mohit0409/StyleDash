import { r as React } from "./index-MMTPd8z_-v4y-rates-split-r1.js";
const useEffect = React.useEffect;
import { h as useLocation } from "./index-MMTPd8z_-v4y-rates-split-r1.js";
import { isInitialServerRenderedRoute, removeInitialServerSchemas } from "./seo-bootstrap-6a6f84738290b674.js";
const PRODUCTION_ORIGIN = "https://vibe4you.in";
const ensureMeta = (attribute, key, content) => {
  let element = document.querySelector(`meta[${attribute}="${key}"]`);
  if (!element) {
    element = document.createElement("meta");
    element.setAttribute(attribute, key);
    document.head.appendChild(element);
  }
  element.setAttribute("content", content);
};
const removeMeta = (attribute, key) => {
  document.querySelector(`meta[${attribute}="${key}"]`)?.remove();
};
const SEO = ({
  title = "Vibe4You - Your City. Your Shops. Your Style.",
  description = "Fashion essentials, trending streetwear, ethnic wear, and footwear from nearby Neemuch stores, with Same Day Delivery and weekend Express Delivery.",
  image,
  type = "website",
  jsonLd,
  noIndex = false,
  productAnalyticsOnly = false
}) => {
  const location = useLocation();
  useEffect(() => {
    if (isInitialServerRenderedRoute(location.pathname, location.search, location.key)) {
      if (!noIndex) return;
      removeInitialServerSchemas();
    } else {
      removeInitialServerSchemas();
    }
    const resolvedTitle = title.includes("Vibe4You") ? title : `${title} | Vibe4You`;
    const canonicalUrl = `${PRODUCTION_ORIGIN}${window.location.pathname}`;
    const imageUrl = image ? new URL(image, PRODUCTION_ORIGIN).href : null;
    document.title = resolvedTitle;
    ensureMeta("name", "description", description);
    ensureMeta("property", "og:title", resolvedTitle);
    ensureMeta("property", "og:description", description);
    ensureMeta("property", "og:url", canonicalUrl);
    ensureMeta("property", "og:type", type);
    ensureMeta("name", "twitter:card", imageUrl ? "summary_large_image" : "summary");
    ensureMeta("name", "twitter:title", resolvedTitle);
    ensureMeta("name", "twitter:description", description);
    if (noIndex) ensureMeta("name", "robots", "noindex,nofollow");
    else removeMeta("name", "robots");
    if (imageUrl) {
      ensureMeta("property", "og:image", imageUrl);
      ensureMeta("name", "twitter:image", imageUrl);
    } else {
      removeMeta("property", "og:image");
      removeMeta("name", "twitter:image");
    }
    let canonical = document.querySelector('link[rel="canonical"]');
    if (!canonical) {
      canonical = document.createElement("link");
      canonical.rel = "canonical";
      document.head.appendChild(canonical);
    }
    canonical.href = canonicalUrl;
    const existingJsonLd = document.getElementById("styledash-seo-jsonld");
    existingJsonLd?.remove();
    if (jsonLd) {
      const script = document.createElement("script");
      script.id = "styledash-seo-jsonld";
      script.type = type === "product" && productAnalyticsOnly ? "application/json" : "application/ld+json";
      script.dataset.productPath = location.pathname;
      script.text = JSON.stringify(jsonLd);
      document.head.appendChild(script);
    }
    return () => {
      document.getElementById("styledash-seo-jsonld")?.remove();
    };
  }, [title, description, image, type, jsonLd, noIndex, productAnalyticsOnly, location.pathname, location.search, location.key]);
  return null;
};
export {
  SEO
};

export { SEO as S };
