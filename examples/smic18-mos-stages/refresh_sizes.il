; In an editable generated schematic, load this file and call
; vcsRefreshSizes(geGetEditCellView()). Inspect the result before saving.
procedure(vcsSizeNumber(data key @optional zeroOk)
  let((v parsed)
    v=cdfFindParamByName(data key)~>value
    when(stringp(v)
      parsed=errset(cdfParseFloatString(v) nil)
      v=car(parsed))
    unless(numberp(v) && (v>0 || (zeroOk && v==0)) error("Check the effective %s value" key))
    v))

procedure(vcsCaption(data owner kind)
  let((w l m)
    case(kind
      ("mos"
        w=vcsSizeNumber(data "w")
        l=vcsSizeNumber(data "l")
        m=vcsSizeNumber(data "m")
        unless(abs(w-vcsSizeNumber(data "fw")*vcsSizeNumber(data "fingers"))<1e-6*w
          error("Check finger width and count on %s" owner))
        sprintf(nil "%s  %g/%g" owner w*m*1e6 l*1e6))
      ("bank" sprintf(nil "%g fingers x %g parallel"
                       vcsSizeNumber(data "fingers") vcsSizeNumber(data "m")))
      ("strip" sprintf(nil "%s  %g kOhm" owner vcsSizeNumber(data "r")/1000))
      ("plate" sprintf(nil "%s  %g x %g um  m=%g" owner
                        vcsSizeNumber(data "w")*1e6 vcsSizeNumber(data "l")*1e6 vcsSizeNumber(data "m")))
      ("voltage" sprintf(nil "%g V" vcsSizeNumber(data "vdc")))
      ("ramp" sprintf(nil "%g to %g V" vcsSizeNumber(data "v1" t) vcsSizeNumber(data "v2")))
      ("timing" sprintf(nil "Start %g us   Rise %g us" vcsSizeNumber(data "td" t)*1e6 vcsSizeNumber(data "tr")*1e6))
      ("external" sprintf(nil "External capacitor  %g nF" vcsSizeNumber(data "c")*1e9))
      ("esr" sprintf(nil "Series ESR  %g Ohm" vcsSizeNumber(data "r")))
      ("dc" sprintf(nil "DC load  %g uA" vcsSizeNumber(data "idc")*1e6))
      ("step" sprintf(nil "%g to %g uA after %g us" vcsSizeNumber(data "i1")*1e6
                      vcsSizeNumber(data "i2")*1e6 vcsSizeNumber(data "td")*1e6))
      ("edges" sprintf(nil "Rise %g us   Fall %g us" vcsSizeNumber(data "tr")*1e6 vcsSizeNumber(data "tf")*1e6))
      ("period" sprintf(nil "Hold %g us   Period %g us" vcsSizeNumber(data "pw")*1e6 vcsSizeNumber(data "per")*1e6))
      (t error("Unknown caption type %s" kind)))))

; Draw using the same effective values and formatting used on later refreshes.
procedure(vcsCreateCaption(cv owner kind xy align size)
  let((inst text fig)
    inst=dbFindAnyInstByName(cv owner)
    unless(inst error("Missing instance %s" owner))
    text=vcsCaption(cdfGetInstCDF(inst) owner kind)
    fig=dbCreateLabel(cv list("text" "drawing") xy text align "R0" "roman" size)
    dbReplaceProp(fig "vcsSizeOwner" "string" owner)
    dbReplaceProp(fig "vcsSizeText" "string" text)
    dbReplaceProp(fig "vcsCaptionKind" "string" kind)
    dbReplaceProp(fig "vcsCaptionCell" "string" inst~>cellName)))

procedure(vcsRefreshSizes(cv)
  let((updates ignored inst newText names owner kind key)
    unless(cv && cv~>libName=="STAGE18_DEMO" &&
           member(cv~>cellName '("MOS_STAGE" "LDO18_REG" "TB_MOS_STAGE")) &&
           cv~>viewName=="schematic" && member(cv~>mode '("a" "w"))
      error("Select a generated schematic in edit mode"))
    ignored=0
    foreach(fig cv~>shapes
      when(fig~>objType=="label" && fig~>vcsSizeOwner
        owner=fig~>vcsSizeOwner
        kind=if(fig~>vcsCaptionKind fig~>vcsCaptionKind "mos")
        key=strcat(owner "/" kind)
        when(member(key names) error("Duplicate caption for %s" key))
        names=cons(key names)
        inst=dbFindAnyInstByName(cv owner)
        if(inst && equal(fig~>theLabel fig~>vcsSizeText) &&
             if(fig~>vcsCaptionCell equal(inst~>cellName fig~>vcsCaptionCell)
                member(inst~>cellName '("n18" "p18")))
          then
            newText=vcsCaption(cdfGetInstCDF(inst) owner kind)
            unless(equal(newText fig~>theLabel) updates=cons(list(fig newText) updates))
          else
            printf("Skipped renamed, replaced or manually annotated %s\n" owner)
            ignored=ignored+1)))
    unless(names error("No generated captions in this view"))
    foreach(pair updates
      car(pair)~>theLabel=cadr(pair)
      dbReplaceProp(car(pair) "vcsSizeText" "string" cadr(pair)))
    printf("Updated %d size captions, skipped %d. Review spacing before saving.\n" length(updates) ignored)
    length(updates)))
