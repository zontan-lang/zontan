const button = document.getElementById("inc");
let count = 0;
button.textContent = "Clicked 0 times";
button.onclick = () => {
  count += 1;
  button.textContent = `Clicked ${count} times`;
};
