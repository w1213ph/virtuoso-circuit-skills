procedure(stageReadEffective(libName cellName pdk)
 let((cv out sep data param comma)
  cv=dbOpenCellViewByType(libName cellName "schematic" "" "r")
  unless(cv error("Cannot read saved MOS stage"))
  out=outfile("effective.json")
  unless(out error("Cannot write effective parameters"))
  fprintf(out "{") sep=""
  foreach(ii cv~>instances
   when(equal(ii~>libName pdk)
    data=cdfGetInstCDF(ii)
    unless(data error("Missing instance CDF for %s" ii~>name))
    fprintf(out "%s%s:{" sep cmpJson(ii~>name)) sep="," comma=""
    foreach(key @CDF_KEYS@
     param=cdfFindParamByName(data key)
     unless(param && param~>value error("Missing effective %s at %s" key ii~>name))
     fprintf(out "%s%s:%s" comma cmpJson(key) cmpJson(param~>value)) comma=",")
    fprintf(out "}")))
  fprintf(out "}\n") close(out) dbClose(cv) t))
