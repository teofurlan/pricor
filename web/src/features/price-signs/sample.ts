/** A made-up list, in the shape a spreadsheet puts on the clipboard. */
export const SAMPLE = [
  ["Código", "Producto", "Precio anterior", "Precio"],
  ["A-101", "Yerba mate 1 kg", "5.200", "4.390"],
  ["A-102", "Galletitas surtidas 400 g", "2.850", "2.290"],
  ["A-103", "Aceite de girasol 1,5 L", "4.900", "3.999,90"],
  ["A-104", "Arroz largo fino 1 kg", "", "1.850"],
  ["A-105", "Fideos tirabuzón 500 g", "1.690", "1.350"],
  ["A-106", "Detergente limón 750 ml", "", "2.480"],
  ["A-107", "Lámpara LED 9 W luz cálida", "3.100", "2.650"],
  ["A-108", "Café molido 500 g", "12.400", "10.900"],
].map((row) => row.join("\t")).join("\n");
