
import { useTranslation } from "react-i18next";

function LanguageSwitcher() {
  const { i18n } = useTranslation();

  const changeLanguage = (language) => {
  i18n.changeLanguage(language);
};

  return (
    <div className="language-switcher">
      <button
        className={i18n.language === "en" ? "selected" : ""}
        onClick={() => changeLanguage("en")}
      >
        EN
      </button>

      <button
        className={i18n.language === "ar" ? "selected" : ""}
        onClick={() => changeLanguage("ar")}
      >
        عربي
      </button>
    </div>
  );
}

export default LanguageSwitcher;
