/* Render the visible SVG with local styles only. No raw file or external assets. */
async function exportRecordMap(svg) {
  const copy = svg.cloneNode(true);
  const {width,height} = svg.viewBox.baseVal;
  copy.setAttribute("width",width);
  copy.setAttribute("height",height);
  const originals = svg.querySelectorAll("text,path,circle,line");
  copy.querySelectorAll("text,path,circle,line").forEach((el,i) => {
    const css = getComputedStyle(originals[i]);
    for (const key of ["font-family","font-weight","font-size","letter-spacing","fill","stroke","stroke-width"]) {
      el.style.setProperty(key,css.getPropertyValue(key));
    }
  });
  const image = new Image();
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(copy)],{type:"image/svg+xml"}));
  try {
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = Math.ceil(2*width);
    canvas.height = Math.ceil(2*height);
    const context = canvas.getContext("2d");
    context.fillStyle = "white";
    context.fillRect(0,0,canvas.width,canvas.height);
    context.drawImage(image,0,0,canvas.width,canvas.height);
    const link = document.createElement("a");
    link.href = canvas.toDataURL("image/png");
    link.download = "oligostore-map.png";
    link.click();
  } finally {
    URL.revokeObjectURL(url);
  }
}
