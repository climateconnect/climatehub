import React, { useContext } from "react";
import getTexts from "../../../public/texts/texts";
import { Project } from "../../types";
import UserContext from "../context/UserContext";
import LocationSearchBar, { LocationCoverageEntity } from "../search/LocationSearchBar";

type Args = {
  projectData: Project;
  handleSetProjectData: Function;
  className?: any;
  hideHelperText?: boolean;
  helperText?: string;
  error?: boolean;
  locationInputRef?: any;
  locationOptionsOpen?: boolean;
  handleSetLocationOptionsOpen?: Function;
  onChangeLocation?: Function; //Set this if you want the component to be controlled
  // On edit pages: the saved project, for the "outside the hub" info text.
  coverageEntity?: LocationCoverageEntity;
};

export default function ProjectLocationSearchBar({
  projectData,
  handleSetProjectData,
  className,
  hideHelperText,
  helperText,
  error,
  locationInputRef,
  locationOptionsOpen,
  handleSetLocationOptionsOpen,
  onChangeLocation,
  coverageEntity,
}: Args) {
  const { locale } = useContext(UserContext);
  const texts = getTexts({ page: "project", locale: locale });
  const PROJECT_TYPES_WITH_ADD_INFO = ["event"];

  const handleChangeLocationString = (newLocationString) => {
    handleSetProjectData({
      ...projectData,
      loc: newLocationString,
    });
  };

  const handleChangeLocation = (location) => {
    if (onChangeLocation) {
      onChangeLocation(location);
    } else {
      handleSetProjectData({
        ...projectData,
        loc: location,
      });
    }
  };

  const handleChangeAdditionalInfoText = (additionalInfo) => {
    handleSetProjectData({
      ...projectData,
      additional_loc_info: additionalInfo,
    });
  };

  const propsByProjectType = {
    event: {
      helperText: texts.event_location_helper_text,
    },
    idea: {
      helperText: "",
    },
    project: {
      helperText: "",
    },
  };

  const additionalProps: any = {};

  //If these props are set the components "open" state is controlled.
  if (locationOptionsOpen && handleSetLocationOptionsOpen) {
    (additionalProps.open = locationOptionsOpen),
      (additionalProps.handleSetOpen = handleSetLocationOptionsOpen);
  }

  return (
    <LocationSearchBar
      className={className}
      label={texts.location}
      helperText={
        hideHelperText
          ? null
          : helperText ?? propsByProjectType[projectData.project_type.type_id]?.helperText
      }
      error={!!error}
      enableExactLocation
      locationContext="entity"
      coverageEntity={coverageEntity}
      value={projectData.loc}
      onChange={handleChangeLocationString}
      onSelect={handleChangeLocation}
      required
      additionalInfoText={projectData.additional_loc_info}
      onChangeAdditionalInfoText={handleChangeAdditionalInfoText}
      enableAdditionalInfo={PROJECT_TYPES_WITH_ADD_INFO.includes(projectData.project_type.type_id)}
      hideHelperText={hideHelperText}
      locationInputRef={locationInputRef}
      {...additionalProps}
    />
  );
}
